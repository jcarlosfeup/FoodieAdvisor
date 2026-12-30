"""FastAPI application factory. Run locally with `uv run foodie-api` (docs at /docs)."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from foodie_api.auth.oidc import OidcProvider
from foodie_api.repository import PostgresRepository, Repository
from foodie_api.routers import auth, health, me, places, restaurants
from foodie_api.settings import ApiHttpSettings, ApiSettings
from foodie_api.users import PostgresUserRepository, UserRepository
from foodie_common.db import make_engine
from foodie_common.logging import configure_logging

logger = logging.getLogger("foodie_api")

PRIVATE_PATH_PREFIXES = ("/api/v1/me", "/api/v1/auth")


def build_auth_providers(settings: ApiSettings, http: httpx.Client) -> dict[str, OidcProvider]:
    providers: dict[str, OidcProvider] = {}
    if settings.auth_google_client_id and settings.auth_google_client_secret:
        providers["google"] = OidcProvider(
            name="google",
            issuer=settings.auth_google_issuer,
            client_id=settings.auth_google_client_id,
            client_secret=settings.auth_google_client_secret.get_secret_value(),
            http=http,
            accepted_issuers=("accounts.google.com",),
        )
    return providers


def create_app(
    settings: ApiSettings | None = None,
    repository: Repository | None = None,
    user_repository: UserRepository | None = None,
    auth_providers: dict[str, OidcProvider] | None = None,
) -> FastAPI:
    """Build the app. Settings, repositories and sign-in providers are resolved at startup unless
    injected (tests)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings or ApiSettings()
        engine = None
        if repository is None or user_repository is None:
            engine = make_engine(app.state.settings, pool_size=5, max_overflow=5)
        app.state.repository = repository or PostgresRepository(engine)
        app.state.user_repository = user_repository or PostgresUserRepository(engine)
        http = httpx.Client(timeout=10, headers={"User-Agent": "FoodieAdvisor-api/0.1"})
        app.state.auth_providers = (
            auth_providers if auth_providers is not None else build_auth_providers(app.state.settings, http)
        )
        if app.state.settings.auth_dev_login:
            logger.warning("AUTH_DEV_LOGIN is enabled: anyone can sign in by name. Development only.")
        yield
        http.close()
        if engine is not None:
            engine.dispose()

    app = FastAPI(
        title="FoodieAdvisor API",
        version="0.1.0",
        description=(
            "Traditional restaurants by city, plus sign-in and saved restaurant lists. "
            "Restaurant data © OpenStreetMap "
            "contributors (ODbL); city data © GeoNames (CC BY 4.0)."
        ),
        lifespan=lifespan,
    )
    cors_origins = (settings or ApiHttpSettings()).api_cors_origins
    # Cross-origin callers may only read public data: no credentials, GET only. The web app itself is
    # same-origin (Vite proxy in development, nginx in the image).
    app.add_middleware(CORSMiddleware, allow_origins=cors_origins, allow_methods=["GET"], allow_headers=["*"])

    @app.middleware("http")
    async def no_store_private(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Account and sign-in responses are private: never cache them."""
        response = await call_next(request)
        if request.url.path.startswith(PRIVATE_PATH_PREFIXES):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(health.router)
    app.include_router(places.router)
    app.include_router(restaurants.router)
    app.include_router(auth.router)
    app.include_router(me.router)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    import foodie_common

    configure_logging()
    settings = ApiSettings()
    options = {}
    if settings.api_reload:
        # Watch only our own source, not the virtualenv or data directories.
        options = {
            "reload": True,
            "reload_dirs": [str(Path(__file__).parent), str(Path(foodie_common.__file__).parent)],
        }
    uvicorn.run(
        "foodie_api.main:app", host=settings.api_host, port=settings.api_port, log_config=None, **options
    )
