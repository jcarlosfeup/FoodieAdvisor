# syntax=docker/dockerfile:1
# Python images of the uv workspace. One file, three targets:
#   docker build --target api .        FastAPI service (foodie-api)
#   docker build --target collector .  ingestion jobs (foodie-collect)
#   docker build --target dbt .        dbt project with its packages installed
# Dependencies come from uv.lock (--frozen) and are installed in a layer of their own, so code
# changes do not reinstall them. Runtime images hold only the virtualenv and run as a non-root user.

ARG PYTHON_IMAGE=python:3.12.13-slim-trixie

FROM ghcr.io/astral-sh/uv:0.13.0 AS uv

FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH
RUN useradd --create-home --uid 10001 --user-group foodie
WORKDIR /app

# Workspace metadata only: enough for uv to resolve the lockfile.
FROM base AS workspace
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0
COPY pyproject.toml uv.lock ./
COPY packages/foodie_common/pyproject.toml packages/foodie_common/
COPY collector/pyproject.toml collector/
COPY api/pyproject.toml api/

FROM workspace AS api-build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package foodie-api --no-install-workspace
COPY packages/foodie_common packages/foodie_common
COPY api api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package foodie-api --no-editable

FROM workspace AS collector-build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package foodie-collector --no-install-workspace
COPY packages/foodie_common packages/foodie_common
COPY collector collector
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package foodie-collector --no-editable

FROM workspace AS dbt-build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --only-group dbt
COPY transformations/dbt transformations/dbt
# dbt_packages/ is gitignored; install the locked packages (package-lock.yml) into the image.
# deps does not connect, but the profile needs its variables to be set.
RUN cd transformations/dbt \
    && POSTGRES_USER=build POSTGRES_PASSWORD=build POSTGRES_DB=build \
       /app/.venv/bin/dbt deps --profiles-dir . \
    && rm -rf logs target

FROM base AS api
COPY --from=api-build /app/.venv /app/.venv
# Listen on all interfaces inside the container; never reload in an image.
ENV API_HOST=0.0.0.0 \
    API_PORT=8000 \
    API_RELOAD=false
USER foodie
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]
CMD ["foodie-api"]

FROM base AS collector
COPY --from=collector-build /app/.venv /app/.venv
# GeoNames downloads are cached here; mount a volume to keep them between runs.
ENV DATA_DIR=/data
RUN mkdir /data && chown foodie:foodie /data
USER foodie
ENTRYPOINT ["foodie-collect"]
CMD ["--help"]

FROM base AS dbt
COPY --from=dbt-build /app/.venv /app/.venv
COPY --from=dbt-build --chown=foodie:foodie /app/transformations/dbt /app/transformations/dbt
WORKDIR /app/transformations/dbt
# No anonymous usage statistics or version checks from the container.
ENV DBT_PROFILES_DIR=/app/transformations/dbt \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    DBT_VERSION_CHECK=false \
    DO_NOT_TRACK=1
USER foodie
ENTRYPOINT ["dbt"]
CMD ["build"]
