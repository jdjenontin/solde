# syntax=docker/dockerfile:1

# ---- Frontend: build the static SvelteKit SPA ----
FROM node:26-slim AS frontend-build
# Node 25+ no longer bundles corepack; it reads pnpm's version from
# package.json `packageManager`, so the image builds with the same pnpm as CI.
RUN npm install -g corepack && corepack enable
WORKDIR /frontend

COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml frontend/.npmrc ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm build

# ---- Backend: FastAPI app, serving the built SPA via app.frontend() ----
FROM python:3.15-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/

# PATH points at the venv `uv sync` creates below (WORKDIR + `.venv`), so the
# CMD can call `fastapi` directly. Going through `uv run` instead
# would re-sync at every container start — and without --no-default-groups it
# would reinstall the dev+test groups this image is built without.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/backend/.venv/bin:$PATH"

WORKDIR /app/backend

# Dependencies first so this layer is cached until pyproject.toml/uv.lock change.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-default-groups --no-install-project

COPY backend/ ./
RUN uv sync --frozen --no-default-groups

# main.py resolves ../../frontend_build relative to app/main.py, i.e. /app/backend/frontend_build
COPY --from=frontend-build /frontend/build /app/backend/frontend_build

RUN useradd --create-home --shell /usr/sbin/nologin app && chown -R app:app /app
USER app

# Same start-up as FastAPI Cloud: the app migrates and seeds the first admin
# itself (app/jobs.py, under an advisory lock), then serves. `fastapi run`
# reads the entrypoint from pyproject's [tool.fastapi].
ENV MIGRATE_ON_STARTUP=true
EXPOSE 8000
CMD ["fastapi", "run", "--host", "0.0.0.0", "--port", "8000"]
