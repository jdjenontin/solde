# Solde: backend

FastAPI (sync) + SQLModel on PostgreSQL 18, layered `api → services →
repositories → DB`. Migrations are Alembic (`migrations/`); tests are pytest
against a real Postgres via testcontainers (`tests/unit`, `tests/integration`).

```sh
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload   # http://localhost:8000, OpenAPI at /docs
uv run pytest                          # needs Docker
uv run ruff check .
```

Setup, deployment and the design docs are in the [root README](../README.md).
