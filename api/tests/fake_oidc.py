"""An in-memory OpenID Connect provider standing in for Google in tests (no network).

It serves discovery, JWKS and a token endpoint through httpx.MockTransport, signs ID tokens with
its own RSA key and enforces PKCE, the client credentials and the redirect URI like a real one.
"""

import base64
import hashlib
import json
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from foodie_api.auth.oidc import OidcProvider


class FakeOidc:
    issuer = "https://accounts.example.test"

    def __init__(self, client_id: str = "test-client", client_secret: str = "test-secret"):
        self.client_id = client_id
        self.client_secret = client_secret
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "key-1"
        self.codes: dict[str, dict[str, Any]] = {}
        self.token_requests = 0

    # --- what the provider publishes ---------------------------------------------------------

    def metadata(self) -> dict[str, str]:
        return {
            "issuer": self.issuer,
            "authorization_endpoint": f"{self.issuer}/authorize",
            "token_endpoint": f"{self.issuer}/token",
            "jwks_uri": f"{self.issuer}/jwks",
        }

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid=self.kid, use="sig", alg="RS256")
        return {"keys": [jwk]}

    def id_token(self, **claims: Any) -> str:
        now = int(time.time())
        payload = {
            "iss": self.issuer,
            "aud": self.client_id,
            "sub": "google-user-1",
            "iat": now,
            "exp": now + 600,
            "email": "ana@example.com",
            "email_verified": True,
            "name": "Ana Silva",
        }
        payload.update(claims)
        payload = {key: value for key, value in payload.items() if value is not None}
        return jwt.encode(payload, self.key, algorithm="RS256", headers={"kid": self.kid})

    # --- the user consenting at the provider -------------------------------------------------

    def authorize(self, authorization_url: str, **claims: Any) -> tuple[str, str]:
        """Simulate the user signing in at the provider. Returns (code, state) for the callback."""
        query = {key: values[0] for key, values in parse_qs(urlparse(authorization_url).query).items()}
        assert query["client_id"] == self.client_id
        assert query["code_challenge_method"] == "S256"
        code = f"code-{len(self.codes) + 1}"
        self.codes[code] = {
            "challenge": query["code_challenge"],
            "redirect_uri": query["redirect_uri"],
            "claims": {"nonce": query["nonce"], **claims},
        }
        return code, query["state"]

    # --- HTTP ------------------------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/.well-known/openid-configuration":
            return httpx.Response(200, json=self.metadata())
        if path == "/jwks":
            return httpx.Response(200, json=self.jwks())
        if path == "/token":
            self.token_requests += 1
            form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
            grant = self.codes.pop(form.get("code", ""), None)
            if (
                grant is None
                or form.get("client_id") != self.client_id
                or form.get("client_secret") != self.client_secret
                or form.get("redirect_uri") != grant["redirect_uri"]
                or _s256(form.get("code_verifier", "")) != grant["challenge"]
            ):
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(
                200, json={"id_token": self.id_token(**grant["claims"]), "token_type": "Bearer"}
            )
        return httpx.Response(404)

    def provider(self) -> OidcProvider:
        http = httpx.Client(transport=httpx.MockTransport(self.handle))
        return OidcProvider("google", self.issuer, self.client_id, self.client_secret, http)


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
