"""Pins the package layering: the lower layers never import the HTTP layer (spec 7.9).

``app.db``, ``app.crypto``, ``app.storage``, ``app.config`` and ``app.identity`` are used by
the API, by the deletion code and by jobs that run without a request. None of them may import
``fastapi``, ``starlette`` or ``app.api``. Imports under ``if TYPE_CHECKING:`` count too: they
still tie the layer to the HTTP code. The files are parsed, not imported, so the test needs no
running service.
"""

import ast
from pathlib import Path

import pytest

SRC_APP = Path(__file__).resolve().parents[2] / "src" / "app"
LOWER_LAYERS = ("app.db", "app.crypto", "app.storage", "app.config", "app.identity")
HTTP_LAYER_PREFIXES = ("fastapi.", "starlette", "app.api")


def _imported_modules(source: Path) -> list[str]:
    """Every module an ``import`` or ``from ... import`` statement in ``source`` names, at any
    depth (inside functions and ``if TYPE_CHECKING:`` blocks included). A relative import
    resolves against the file's own package."""
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    package = ".".join(("app", *source.relative_to(SRC_APP).parent.parts))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0]
                modules.append(f"{base}.{node.module}" if node.module else base)
            elif node.module:
                modules.append(node.module)
    return modules


@pytest.mark.parametrize("layer", LOWER_LAYERS)
def test_lower_layers_never_import_the_http_layer(layer: str) -> None:
    files = sorted((SRC_APP / layer.removeprefix("app.")).rglob("*.py"))
    imported = [module for source in files for module in _imported_modules(source)]
    assert not [m for m in imported if m == "fastapi" or m.startswith(HTTP_LAYER_PREFIXES)]
    assert files  # the package exists, so the check is not vacuous
