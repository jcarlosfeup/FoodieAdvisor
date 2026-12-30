"""Sign-in and sign-out.

Google sign-in is an OpenID Connect authorization code flow with PKCE:
  1. GET /api/v1/auth/google/login stores a pending sign-in (state, nonce, PKCE verifier) and
     redirects the browser to Google.
  2. Google redirects back to /api/v1/auth/google/callback with a code; the API swaps it for an ID
     token, verifies it, finds or creates the user, sets the session cookie and redirects to the
     page the user came from.
Failures redirect to "/?signin=failed" so the web app can explain, instead of showing raw JSON.
"""

import logging
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from foodie_api.auth.oidc import Identity, OidcProvider, SignInError, new_pkce
from foodie_api.auth.tokens import hash_token, new_token, safe_return_to
from foodie_api.dependencies import (
    SESSION_COOKIE,
    get_auth_providers,
    get_settings,
    get_user_repository,
    require_app_request,
)
from foodie_api.schemas import AuthProviders, Me, Name
from foodie_api.settings import ApiSettings
from foodie_api.users import PendingSignIn, UserRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

PENDING_SIGN_IN_TTL = timedelta(minutes=10)
FAILED_SIGN_IN_PATH = "/?signin=failed"


def redirect_uri(settings: ApiSettings, provider: str) -> str:
    return f"{settings.app_public_url.rstrip('/')}/api/v1/auth/{provider}/callback"


def start_session(response: Response, users: UserRepository, settings: ApiSettings, user_id: UUID) -> str:
    """Create a session and set its cookie. Returns the stored token hash."""
    token = new_token()
    ttl = timedelta(days=settings.auth_session_days)
    users.create_session(user_id, hash_token(token), ttl)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(ttl.total_seconds()),
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    return hash_token(token)


def end_session(response: Response, settings: ApiSettings) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, secure=settings.auth_cookie_secure, samesite="lax"
    )


def _provider(providers: dict[str, OidcProvider], name: str) -> OidcProvider:
    provider = providers.get(name)
    if provider is None:
        raise HTTPException(status_code=404, detail=f"sign-in with {name} is not configured")
    return provider


@router.get("/providers", response_model=AuthProviders)
def list_providers(
    providers: Annotated[dict[str, OidcProvider], Depends(get_auth_providers)],
    settings: Annotated[ApiSettings, Depends(get_settings)],
) -> AuthProviders:
    return AuthProviders(google="google" in providers, dev=settings.auth_dev_login)


@router.get("/{provider_name}/login", responses={302: {"description": "Redirect to the provider"}})
def login(
    provider_name: str,
    providers: Annotated[dict[str, OidcProvider], Depends(get_auth_providers)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[ApiSettings, Depends(get_settings)],
    return_to: Annotated[str | None, Query(max_length=500)] = None,
) -> RedirectResponse:
    provider = _provider(providers, provider_name)
    state, nonce, pkce = new_token(), new_token(), new_pkce()
    users.save_pending_sign_in(
        hash_token(state),
        PendingSignIn(provider.name, pkce.verifier, nonce, safe_return_to(return_to)),
        PENDING_SIGN_IN_TTL,
    )
    url = provider.authorization_url(redirect_uri(settings, provider.name), state, nonce, pkce.challenge)
    return RedirectResponse(url, status_code=302)


@router.get("/{provider_name}/callback", responses={302: {"description": "Redirect back to the app"}})
def callback(
    provider_name: str,
    providers: Annotated[dict[str, OidcProvider], Depends(get_auth_providers)],
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[ApiSettings, Depends(get_settings)],
    state: Annotated[str | None, Query(max_length=200)] = None,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    provider = _provider(providers, provider_name)
    pending = users.take_pending_sign_in(hash_token(state)) if state else None
    if error or not code or pending is None or pending.provider != provider.name:
        # Cancelled at the provider, expired, replayed or forged: nothing is signed in.
        logger.info(
            "sign-in not completed", extra={"provider": provider.name, "reason": error or "invalid_state"}
        )
        return RedirectResponse(FAILED_SIGN_IN_PATH, status_code=302)
    try:
        identity = provider.exchange_code(
            code, pending.code_verifier, redirect_uri(settings, provider.name), pending.nonce
        )
    except SignInError as sign_in_error:
        logger.warning("sign-in rejected", extra={"provider": provider.name, "error": str(sign_in_error)})
        return RedirectResponse(FAILED_SIGN_IN_PATH, status_code=302)
    response = RedirectResponse(pending.return_to, status_code=302)
    start_session(response, users, settings, users.sign_in(identity))
    return response


class DevLogin(BaseModel):
    display_name: Name


@router.post(
    "/dev/login",
    response_model=Me,
    dependencies=[Depends(require_app_request)],
    responses={404: {"description": "Development login is disabled"}},
)
def dev_login(
    body: DevLogin,
    response: Response,
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[ApiSettings, Depends(get_settings)],
) -> Me:
    """Development only (AUTH_DEV_LOGIN=true): sign in as a named test user, no password."""
    if not settings.auth_dev_login:
        raise HTTPException(status_code=404, detail="Not Found")
    identity = Identity(provider="dev", subject=body.display_name.lower(), email=None, name=body.display_name)
    token_hash = start_session(response, users, settings, users.sign_in(identity))
    me = users.user_for_session(token_hash)
    assert me is not None
    return me


@router.post("/logout", status_code=204, dependencies=[Depends(require_app_request)])
def logout(
    request: Request,
    response: Response,
    users: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[ApiSettings, Depends(get_settings)],
) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        users.delete_session(hash_token(token))
    end_session(response, settings)
