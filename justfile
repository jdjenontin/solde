set dotenv-load := true

# Start the local Postgres dev database
dev-db:
    docker compose up -d postgres

# Stop the local Postgres dev database
dev-db-down:
    docker compose down

# Apply Alembic migrations
migrate:
    cd backend && uv run alembic upgrade head

# Create a new Alembic migration (autogenerate, hand-review before committing)
migration name:
    cd backend && uv run alembic revision --autogenerate -m "{{name}}"

# First-run seed: creates the admin user from .env if the users table is empty
seed:
    cd backend && uv run python -m app.seed

# Run the backend dev server
backend:
    cd backend && uv run uvicorn app.main:app --host 0.0.0.0 --reload

# Run the backend dev server with full request logging (query, headers, body)
backend-debug:
    cd backend && DEBUG=true uv run uvicorn app.main:app --host 0.0.0.0 --reload

# Run the frontend dev server
frontend:
    cd frontend && pnpm dev

# Build the frontend static SPA into frontend/build, where app.frontend()
# (app/main.py) picks it up and serves it from the backend
build-frontend:
    cd frontend && pnpm build
    # Each `just` line is its own shell, so the `cd` above doesn't carry over —
    # these paths are relative to the justfile's directory.
    rm -rf backend/frontend_build && mkdir -p backend/frontend_build
    cp -r frontend/build/. backend/frontend_build/

# FastAPI Cloud builds only the Python side, so the SPA is built here and
# uploaded with it (backend/.fastapicloudignore un-ignores it). First run:
# `cd backend && uv run fastapi login`, and set the env vars from README.

# Deploy to FastAPI Cloud (builds the SPA first)
deploy: build-frontend
    cd backend && uv run fastapi deploy

# Dump the compose Postgres to DIR as a pg_dump -Fc archive (30-day rotation)
backup dir="backups":
    scripts/backup.sh "{{dir}}"

# Restore a backup archive into the compose Postgres. Stop the app first:
# `docker compose stop app` — the restore replaces the whole database.
restore file:
    scripts/restore.sh "{{file}}"

# Prove backups restore: dump, restore into a scratch DB, compare row counts
backup-check:
    scripts/backup_roundtrip.sh

# Run backend tests (requires Docker for testcontainers)
test-backend:
    cd backend && uv run pytest

# Export the OpenAPI schema and regenerate frontend TS types
gen-types:
    cd backend && uv run python -m app.scripts.export_openapi
    cd frontend && pnpm exec openapi-typescript ../backend/openapi.json -o src/lib/api/schema.d.ts

# Lint the backend
lint:
    cd backend && uv run ruff check .

# Runs Playwright against the built SPA served by FastAPI, on a throwaway
# `solde_e2e` database in the compose Postgres (dropped and recreated every
# run). Needs `just dev-db` and the Playwright Chromium, installed once with
# `cd frontend && pnpm exec playwright install chromium`.

# v3.0 e2e smoke over the core loop (login → account → expense → import → budget)
e2e: build-frontend
    docker compose exec -T postgres dropdb --if-exists -U "${POSTGRES_USER:-solde}" solde_e2e
    docker compose exec -T postgres createdb -U "${POSTGRES_USER:-solde}" solde_e2e
    cd backend && DATABASE_URL="{{e2e_database_url}}" uv run alembic upgrade head
    cd backend && DATABASE_URL="{{e2e_database_url}}" ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD=change-me uv run python -m app.seed
    cd frontend && DATABASE_URL="{{e2e_database_url}}" ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD=change-me \
        SESSION_COOKIE_SECURE=false DEBUG=false \
        pnpm exec playwright test

e2e_database_url := "postgresql+psycopg://" + env("POSTGRES_USER", "solde") + ":" + env("POSTGRES_PASSWORD", "solde") + "@localhost:" + env("POSTGRES_PORT", "5432") + "/solde_e2e"
