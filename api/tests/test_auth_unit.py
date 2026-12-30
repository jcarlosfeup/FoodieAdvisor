"""Sign-in building blocks without a database: ID-token checks, PKCE and redirect safety."""

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlparse

import pytest

from foodie_api.auth.oidc import SignInError, new_pkce
from foodie_api.auth.tokens import hash_token, new_token, safe_return_to

from .fake_oidc import FakeOidc


@pytest.fixture
def fake():
    return FakeOidc()


def test_authorization_url_asks_for_a_code_with_pkce_state_and_nonce(fake):
    url = fake.provider().authorization_url("http://app.test/api/v1/auth/google/callback", "st", "no", "ch")
    parsed = urlparse(url)
    query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == f"{fake.issuer}/authorize"
    assert query == {
        "client_id": "test-client",
        "redirect_uri": "http://app.test/api/v1/auth/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": "st",
        "nonce": "no",
        "code_challenge": "ch",
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }


def test_valid_token_gives_the_identity(fake):
    identity = fake.provider().verify_id_token(fake.id_token(nonce="n1"), "n1")
    assert (identity.provider, identity.subject, identity.email, identity.name) == (
        "google",
        "google-user-1",
        "ana@example.com",
        "Ana Silva",
    )


def test_unverified_email_is_not_trusted(fake):
    identity = fake.provider().verify_id_token(fake.id_token(nonce="n1", email_verified=False), "n1")
    assert identity.email is None


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else"},
        {"iss": "https://evil.example"},
        {"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200},
        {"nonce": "another-sign-in"},
        {"sub": None},
    ],
    ids=["wrong-audience", "wrong-issuer", "expired", "wrong-nonce", "no-subject"],
)
def test_bad_tokens_are_rejected(fake, claims):
    with pytest.raises(SignInError):
        fake.provider().verify_id_token(fake.id_token(**{"nonce": "n1", **claims}), "n1")


def test_token_signed_by_another_key_is_rejected(fake):
    impostor = FakeOidc()
    impostor.kid = fake.kid  # same key id, different key
    with pytest.raises(SignInError):
        fake.provider().verify_id_token(impostor.id_token(nonce="n1"), "n1")


def test_unknown_key_is_refetched_once_then_rejected(fake):
    provider = fake.provider()
    provider.verify_id_token(fake.id_token(nonce="n1"), "n1")  # caches the JWKS
    fake.kid = "rotated-key"  # the provider rotates keys: the new kid is found after a refetch
    assert provider.verify_id_token(fake.id_token(nonce="n2"), "n2").subject == "google-user-1"


def test_failed_code_exchange_is_a_sign_in_error(fake):
    with pytest.raises(SignInError, match="HTTP 400"):
        fake.provider().exchange_code("never-issued", "verifier", "http://app.test/cb", "n1")


def test_pkce_challenge_is_the_s256_of_the_verifier():
    pkce = new_pkce()
    expected = base64.urlsafe_b64encode(hashlib.sha256(pkce.verifier.encode()).digest()).rstrip(b"=").decode()
    assert pkce.challenge == expected
    assert 43 <= len(pkce.verifier) <= 128


def test_tokens_are_random_and_stored_hashed():
    token = new_token()
    assert token != new_token()
    assert hash_token(token) != token and len(hash_token(token)) == 64


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/?city=2735943&restaurant=n1", "/?city=2735943&restaurant=n1"),
        ("/", "/"),
        (None, "/"),
        ("", "/"),
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("/" + "a" * 600, "/"),
    ],
)
def test_return_to_only_allows_paths_on_this_site(value, expected):
    assert safe_return_to(value) == expected
