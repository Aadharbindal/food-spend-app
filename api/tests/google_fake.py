"""A stand-in for Google Cloud Storage's JSON API and the metadata server, as Google documents
them (read 27 Dec 2026): conditional uploads, paged listings, deletes and 404s. It proves the
client's own logic, not Google's behaviour: the hosted setup repeats the ledger tests on a real
bucket."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import unquote

import httpx

BUCKET = "test-bucket"
TOKEN = "ya29.test-access-token"  # noqa: S105 - made up
_OBJECTS = f"/storage/v1/b/{BUCKET}/o"


def _error(status: int, reason: str) -> httpx.Response:
    """Google's error body. It quotes the object, which the client must not repeat."""
    detail = {"code": status, "message": "No such object: secret-name"}
    return httpx.Response(status, json={"error": {**detail, "errors": [{"reason": reason}]}})


@dataclass
class FakeGoogle:
    """The objects of one bucket. `requests` keeps every request; `fail_with` answers each
    storage call with that status."""

    page_size: int = 1000
    token_seconds: int = 3600
    objects: dict[str, bytes] = field(default_factory=dict[str, bytes])
    requests: list[httpx.Request] = field(default_factory=list[httpx.Request])
    fail_with: int | None = None

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._answer))

    def count(self, host: str) -> int:
        return sum(request.url.host == host for request in self.requests)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "metadata.google.internal":
            assert request.headers["Metadata-Flavor"] == "Google"
            body = {"access_token": TOKEN, "expires_in": self.token_seconds, "token_type": "Bearer"}
            return httpx.Response(200, json=body)
        assert request.url.host == "storage.googleapis.com"
        assert request.url.scheme == "https"
        if request.headers["Authorization"] != f"Bearer {TOKEN}":
            return _error(401, "authError")
        if self.fail_with is not None:
            return _error(self.fail_with, "backendError")
        path = request.url.raw_path.decode().split("?")[0]
        if request.method == "POST" and path == f"/upload{_OBJECTS}":
            return self._insert(request)
        if request.method == "GET" and path == _OBJECTS:
            return self._list(request)
        # A name's own slashes must arrive encoded, or it is another path.
        encoded = path.rsplit("/", 1)[-1]
        name = unquote(encoded)
        if request.method == "GET" and path == f"/download{_OBJECTS}/{encoded}":
            assert request.url.params["alt"] == "media"
            if name not in self.objects:
                return _error(404, "notFound")
            return httpx.Response(200, content=self.objects[name])
        assert (request.method, path) == ("DELETE", f"{_OBJECTS}/{encoded}")
        if self.objects.pop(name, None) is None:
            return _error(404, "notFound")
        return httpx.Response(204)

    def _insert(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        assert params["uploadType"] == "media"
        if params.get("ifGenerationMatch") == "0" and params["name"] in self.objects:
            return _error(412, "conditionNotMet")
        self.objects[params["name"]] = request.content
        return httpx.Response(200, json={"kind": "storage#object"})

    def _list(self, request: httpx.Request) -> httpx.Response:
        start = int(request.url.params.get("pageToken", "0"))
        end = start + self.page_size
        names = sorted(self.objects)
        body: dict[str, object] = {"kind": "storage#objects"}
        if names[start:end]:  # `items` is absent from an empty page
            body["items"] = [{"name": name} for name in names[start:end]]
        if end < len(names):
            body["nextPageToken"] = str(end)
        return httpx.Response(200, content=json.dumps(body))
