from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from foodie_api.auth.oidc import OidcProvider
from foodie_api.auth.tokens import hash_token
from foodie_api.repository import Repository
from foodie_api.schemas import Me
from foodie_api.settings import ApiSettings
from foodie_api.users import UserRepository

SESSION_COOKIE = "foodie_session"
# Sent by the web app on every request that changes data. Browsers only let a page add a custom
# header to a cross-site request after a CORS preflight, which this API never grants, so a
# forged request from another site cannot carry it (CSRF protection on top of SameSite=Lax).
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "FoodieAdvisor"


def get_repository(request: Request) -> Repository:
    return request.app.state.repository


def get_settings(request: Request) -> ApiSettings:
    return request.app.state.settings


def get_user_repository(request: Request) -> UserRepository:
    return request.app.state.user_repository


def get_auth_providers(request: Request) -> dict[str, OidcProvider]:
    return request.app.state.auth_providers


def current_user_or_none(
    request: Request, users: Annotated[UserRepository, Depends(get_user_repository)]
) -> Me | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return users.user_for_session(hash_token(token))


def current_user(user: Annotated[Me | None, Depends(current_user_or_none)]) -> Me:
    if user is None:
        raise HTTPException(status_code=401, detail="sign in required")
    return user


def require_app_request(x_requested_with: Annotated[str | None, Header()] = None) -> None:
    if x_requested_with != CSRF_VALUE:
        raise HTTPException(status_code=403, detail=f"missing {CSRF_HEADER} header")
