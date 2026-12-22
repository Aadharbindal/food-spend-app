"""Pins the package layering: the lower layers never import the HTTP layer (spec 7.9).

``app.db``, ``app.crypto``, ``app.storage``, ``app.config`` and ``app.identity`` are used by
the API, by the deletion code and by jobs that run without a request; ``app.jobs`` is those
jobs, run from the ``fsa-jobs`` CLI with no HTTP layer at all. None of them may import
``fastapi``, ``starlette`` or ``app.api``. Imports under ``if TYPE_CHECKING:`` count too: they
still tie the layer to the HTTP code. The files are parsed, not imported, so the test needs no
running service.
"""

import ast
from pathlib import Path

import pytest

SRC_APP = Path(__file__).resolve().parents[2] / "src" / "app"
LOWER_LAYERS = ("app.db", "app.crypto", "app.storage", "app.config", "app.identity", "app.jobs")
HTTP_LAYER_PREFIXES = ("fastapi.", "starlette", "app.api")


def _imported_modules(source: Path) -> list[str]:
    """Every module an ``import`` or ``from ... import`` statement in ``source`` names, at any
    depth (inside functions and ``if TYPE_CHECKING:`` blocks included). A relative import
    resolves against the file's own package."""
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    package = ".".join(("app", *source.relative_to(SRC_APP).parent.parts))
    return _modules_named(tree, package)


def _modules_named(tree: ast.AST, package: str) -> list[str]:
    """The modules the imports in ``tree`` name, for a file in ``package``. For
    ``from X import name`` both ``X`` and ``X.name`` are recorded: ``name`` may be a submodule
    (``from app import api`` imports ``app.api``)."""
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0]
                module = f"{base}.{node.module}" if node.module else base
            else:
                module = node.module or ""
            modules.append(module)
            modules.extend(f"{module}.{alias.name}" for alias in node.names)
    return modules


def _is_http_layer(module: str) -> bool:
    return module == "fastapi" or module.startswith(HTTP_LAYER_PREFIXES)


@pytest.mark.parametrize("layer", LOWER_LAYERS)
def test_lower_layers_never_import_the_http_layer(layer: str) -> None:
    files = sorted((SRC_APP / layer.removeprefix("app.")).rglob("*.py"))
    imported = [module for source in files for module in _imported_modules(source)]
    assert not [m for m in imported if _is_http_layer(m)]
    assert files  # the package exists, so the check is not vacuous


@pytest.mark.parametrize(
    "statement",
    [
        "import fastapi",
        "from fastapi import Depends",
        "from starlette.requests import Request",
        "import app.api.errors",
        "from app.api import errors",
        "from app import api",
        "from .. import api",
        "from ..api import state",
        "def f():\n    from app import api as http",
    ],
)
def test_every_form_of_an_http_import_is_seen(statement: str) -> None:
    """Self-test: each way of naming the HTTP layer is caught, as if written in ``app.db``."""
    assert any(_is_http_layer(m) for m in _modules_named(ast.parse(statement), "app.db"))


@pytest.mark.parametrize(
    "statement", ["from app import db", "from . import pool", "from ..identity import Caller"]
)
def test_lower_layer_imports_pass(statement: str) -> None:
    assert not any(_is_http_layer(m) for m in _modules_named(ast.parse(statement), "app.db"))
