"""Dump the FastAPI OpenAPI schema to a file, offline (no running server
needed), so the frontend can regenerate its typed client from it."""

import json
from pathlib import Path

from app.main import app

_OUTPUT_PATH = Path(__file__).resolve().parent.parent.parent / "openapi.json"


def main() -> None:
    schema = app.openapi()
    _OUTPUT_PATH.write_text(json.dumps(schema, indent=2))
    print(f"Wrote OpenAPI schema to {_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
