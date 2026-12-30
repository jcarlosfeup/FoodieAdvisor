"""OpenID Connect sign-in (authorization code flow with PKCE), used for "Sign in with Google".

The provider is generic: its endpoints come from the issuer's discovery document, so another
OpenID provider can be added with its issuer URL and client credentials. Only the user's identity
(subject, email, name) is read from the ID token; no other provider data is requested or stored.
"""

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

# Clock skew tolerated when checking the ID token's exp/iat.
LEEWAY_SECONDS = 60
METADATA_TTL_SECONDS = 3600


class SignInError(Exception):
    """The provider's answer could not be accepted (bad token, wrong audience, replay...)."""


@dataclass(frozen=True)
class Identity:
    provider: str
    subject: str
    email: str | None
    name: str | None


@dataclass(frozen=True)
class Pkce:
    verifier: str
    challenge: str


def new_pkce() -> Pkce:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return Pkce(verifier=verifier, challenge=challenge)


class OidcProvider:
    def __init__(
        self,
        name: str,
        issuer: str,
        client_id: str,
        client_secret: str,
        http: httpx.Client,
        accepted_issuers: tuple[str, ...] = (),
        scope: str = "openid email profile",
    ):
        self.name = name
        self.issuer = issuer.rstrip("/")
        self.client_id = client_id
        self._client_secret = client_secret
        self.http = http
        # Google signs some tokens with the issuer written without https://.
        self.accepted_issuers = (self.issuer, *accepted_issuers)
        self.scope = scope
        self._metadata: dict[str, Any] | None = None
        self._metadata_at = 0.0
        self._jwks: dict[str, Any] | None = None

    def metadata(self) -> dict[str, Any]:
        if self._metadata is None or time.monotonic() - self._metadata_at > METADATA_TTL_SECONDS:
            response = self.http.get(f"{self.issuer}/.well-known/openid-configuration")
            response.raise_for_status()
            self._metadata = response.json()
            self._metadata_at = time.monotonic()
            self._jwks = None
        return self._metadata

    def authorization_url(self, redirect_uri: str, state: str, nonce: str, code_challenge: str) -> str:
        query = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": self.scope,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{self.metadata()['authorization_endpoint']}?{urlencode(query)}"

    def exchange_code(self, code: str, code_verifier: str, redirect_uri: str, nonce: str) -> Identity:
        """Swap the authorization code for tokens and return the verified identity."""
        response = self.http.post(
            self.metadata()["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": self.client_id,
                "client_secret": self._client_secret,
                "code_verifier": code_verifier,
            },
            headers={"Accept": "application/json"},
        )
        if response.status_code != 200:
            raise SignInError(f"token endpoint answered HTTP {response.status_code}")
        id_token = response.json().get("id_token")
        if not isinstance(id_token, str):
            raise SignInError("no id_token in the token response")
        return self.verify_id_token(id_token, nonce)

    def verify_id_token(self, id_token: str, nonce: str) -> Identity:
        try:
            key = self._signing_key(jwt.get_unverified_header(id_token).get("kid"))
            claims = jwt.decode(
                id_token,
                key=key,
                algorithms=["RS256"],
                audience=self.client_id,
                leeway=LEEWAY_SECONDS,
                options={"require": ["iss", "sub", "aud", "exp", "iat"]},
            )
        except jwt.PyJWTError as error:
            raise SignInError(f"invalid ID token: {error}") from error
        if claims.get("iss") not in self.accepted_issuers:
            raise SignInError("ID token from an unexpected issuer")
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise SignInError("ID token nonce does not match this sign-in")
        # Only trust an email the provider has verified.
        email = claims.get("email") if claims.get("email_verified") is True else None
        return Identity(provider=self.name, subject=str(claims["sub"]), email=email, name=claims.get("name"))

    def _signing_key(self, kid: str | None) -> Any:
        for refresh in (False, True):  # refetch once: the provider may have rotated its keys
            if refresh or self._jwks is None:
                response = self.http.get(self.metadata()["jwks_uri"])
                response.raise_for_status()
                self._jwks = response.json()
            for jwk in self._jwks.get("keys", []):
                if jwk.get("kid") == kid:
                    return jwt.PyJWK(jwk).key
        raise SignInError("ID token signed with an unknown key")
