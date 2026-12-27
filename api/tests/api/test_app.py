"""The app factory, the version gate on /v1 and the OpenAPI document."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.api.support import CURRENT_VERSION

from app.api import app as app_module
from app.api import openapi_dump
from app.api.app import create_app
from app.api.auth import deletion_caller
from app.api.errors import ApiErrorCode, error_for
from app.api.openapi_dump import OPENAPI_PATH, render_openapi
from app.config import Settings


def test_health_is_ok_for_a_current_app(client: TestClient) -> None:
    response = client.get("/v1/health", headers=CURRENT_VERSION)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_names_the_release_when_there_is_one(settings: Settings) -> None:
    """The deploy waits for it: the old release goes on answering until the new one is up."""
    built = settings.model_copy(update={"release": "abc123"})
    for given, header in ((built, "abc123"), (settings, None)):
        response = TestClient(create_app(given)).get("/v1/health", headers=CURRENT_VERSION)
        assert response.headers.get("X-Release") == header


def test_newer_app_passes_the_version_gate(client: TestClient) -> None:
    response = client.get("/v1/health", headers={"X-App-Version": "1.10.0"})
    assert response.status_code == 200


@pytest.mark.parametrize("headers", [{}, {"X-App-Version": "0.0.1"}, {"X-App-Version": "junk"}])
def test_health_needs_app_version(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/v1/health", headers=headers)
    assert response.status_code == 426
    assert response.json()["error"]["code"] == "app_update_required"


def test_every_route_but_the_account_deletion_needs_app_version(settings: Settings) -> None:
    """An app too old for everything else still deletes the account (the privacy notice promises
    it at any time). The deletion's own guards stay: here its caller check answers."""
    app = create_app(settings)

    def refuse() -> None:
        raise error_for(ApiErrorCode.UNAUTHORIZED)

    app.dependency_overrides[deletion_caller] = refuse
    client = TestClient(app)
    answers = {
        (method, path): client.request(method, path).status_code
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert answers.pop(("delete", "/v1/me")) == 401
    assert len(answers) > 5
    assert set(answers.values()) == {426}


def test_create_app_without_settings_loads_them(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "get_settings", Settings.placeholder)
    response = TestClient(create_app()).get("/v1/health", headers=CURRENT_VERSION)
    assert response.status_code == 200


API_DOC_PATHS = ["/docs", "/redoc", "/openapi.json"]


@pytest.mark.parametrize("path", API_DOC_PATHS)
def test_api_docs_are_hidden_by_default(client: TestClient, path: str) -> None:
    """Outside local development the interactive docs and the schema are not served."""
    response = client.get(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("path", API_DOC_PATHS)
def test_api_docs_are_served_when_the_settings_expose_them(settings: Settings, path: str) -> None:
    exposed = settings.model_copy(update={"expose_api_docs": True})
    response = TestClient(create_app(exposed)).get(path)
    assert response.status_code == 200


def test_openapi_document_renders_while_the_docs_are_hidden(settings: Settings) -> None:
    """`fsa-api-openapi` builds the schema from the app even though it is not served."""
    assert not settings.expose_api_docs
    assert create_app(settings).openapi()["paths"]


def test_openapi_is_fresh() -> None:
    """Fails when an endpoint changed without `uv run fsa-api-openapi` being run."""
    assert OPENAPI_PATH.read_text(encoding="utf-8") == render_openapi()


def test_openapi_lists_every_error_code() -> None:
    schema = json.loads(render_openapi())
    codes = schema["components"]["schemas"]["ApiErrorCode"]["enum"]
    assert codes == [code.value for code in ApiErrorCode]


def test_openapi_holds_no_placeholder_secret() -> None:
    assert "placeholder" not in render_openapi().lower()


def test_dump_writes_then_check_passes(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"
    assert openapi_dump.main([], path=target) == 0
    assert target.read_bytes() == render_openapi().encode()
    assert openapi_dump.main(["--check"], path=target) == 0


def test_check_fails_on_a_stale_document(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"
    target.write_text("{}\n", encoding="utf-8")
    assert openapi_dump.main(["--check"], path=target) == 1


def test_check_fails_on_a_missing_document(tmp_path: Path) -> None:
    assert openapi_dump.main(["--check"], path=tmp_path / "absent.json") == 1
