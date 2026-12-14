"""Constants and assertions shared by the API tests."""

import httpx

# The placeholder settings in conftest require app version 1.0.0.
CURRENT_VERSION = {"X-App-Version": "1.0.0"}


def assert_error(response: httpx.Response, status: int, code: str) -> None:
    """The response is the error body with this status and code, for its own request ID."""
    assert response.status_code == status
    body = response.json()
    assert body["error"]["code"] == code
    assert body["error"]["request_id"] == response.headers["X-Request-ID"]
