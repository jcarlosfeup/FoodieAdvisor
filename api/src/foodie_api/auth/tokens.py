"""Random tokens and the checks around redirects after sign-in."""

import hashlib
import re
import secrets

MAX_RETURN_TO_LENGTH = 500
# A same-site path: starts with one "/", no scheme, no "//" or backslash that a browser could
# turn into another host (open-redirect protection).
_SAFE_PATH = re.compile(r"^/(?![/\\])[^\\\s]*$")


def new_token() -> str:
    """An unguessable token for cookies, OAuth state and nonces (256 bits)."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """What is stored in the database instead of the token itself."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def safe_return_to(value: str | None) -> str:
    """Where to send the browser after sign-in: a path on this site, else the home page."""
    if value and len(value) <= MAX_RETURN_TO_LENGTH and _SAFE_PATH.match(value):
        return value
    return "/"
