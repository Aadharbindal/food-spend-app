"""``fsa-api-openapi``: writes ``api/openapi.json``; with ``--check``, fails if it is stale.

The document is built with placeholder settings, which hold no secret and do not change the
schema, so the output is the same on every machine.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.api.app import create_app
from app.api.settings import Settings

__all__ = ["OPENAPI_PATH", "main", "render_openapi"]

OPENAPI_PATH = Path(__file__).resolve().parents[3] / "openapi.json"


def render_openapi() -> str:
    schema = create_app(settings=Settings.placeholder()).openapi()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None, path: Path = OPENAPI_PATH) -> int:
    args = sys.argv[1:] if argv is None else argv
    rendered = render_openapi()
    if "--check" in args:
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != rendered:
            print(f"{path.name} is stale: run `uv run fsa-api-openapi` and commit it.")
            return 1
        print(f"{path.name} is up to date.")
        return 0
    path.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"wrote {path.name}")
    return 0
