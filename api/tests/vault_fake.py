"""A stand-in for the vault, the second Supabase project: its sign-in and its Storage, as the
local stack answers (`app.storage.bucket` lists the behaviour). It proves the client's own logic;
`supabase/hosted/vault.sql` holds the rules, which `tests/db/test_vault_rules.py` tests."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx
from pydantic import AnyHttpUrl, SecretStr

from app.config import VaultSettings

EMAIL = "ledger-writer@example.com"
PASSWORD = "vault-pass-made-up"  # noqa: S105 - made up
PUBLISHABLE_KEY = "sb_publishable_made_up"
VAULT_URL = "https://vault.example.test"


def vault_settings() -> VaultSettings:
    return VaultSettings(
        url=AnyHttpUrl(VAULT_URL),
        publishable_key=SecretStr(PUBLISHABLE_KEY),
        email=EMAIL,
        password=SecretStr(PASSWORD),
    )


def _error(status: int, code: str) -> httpx.Response:
    """Storage's error body. It quotes the object, which the client must not repeat."""
    body = {"statusCode": str(status), "message": "secret-name was refused", "code": code}
    return httpx.Response(400, json=body)


@dataclass
class FakeVault:
    """Objects by `bucket/name`. `requests` keeps every request; `fail_with` answers each storage
    call, and `refuse_sign_in` each sign-in, with an error."""

    token_seconds: int = 3600
    objects: dict[str, bytes] = field(default_factory=dict[str, bytes])
    requests: list[httpx.Request] = field(default_factory=list[httpx.Request])
    fail_with: int | None = None
    refuse_sign_in: bool = False
    sign_ins: int = 0

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._answer))

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert str(request.url).startswith(VAULT_URL)
        assert request.headers["apikey"] == PUBLISHABLE_KEY
        path = request.url.path
        if path == "/auth/v1/token":
            return self._sign_in(request)
        if request.headers["Authorization"] != f"Bearer {self._token()}":
            return _error(403, "InvalidJWT")
        if self.fail_with is not None:
            return httpx.Response(self.fail_with, json={"code": "InternalError"})
        target = path.removeprefix("/storage/v1/object/")
        if request.method == "POST" and target.startswith("list-v2/"):
            return self._list(f"{target.removeprefix('list-v2/')}/")
        if request.method == "POST":
            assert request.headers["x-upsert"] == "false"
            if target in self.objects:
                return _error(409, "KeyAlreadyExists")
            self.objects[target] = request.content
            return httpx.Response(200, json={"Key": target})
        if request.method == "GET":
            if target not in self.objects:
                return _error(404, "NoSuchKey")
            return httpx.Response(200, content=self.objects[target])
        assert request.method == "DELETE"
        names = [f"{target}/{name}" for name in json.loads(request.content)["prefixes"]]
        gone = [name for name in names if self.objects.pop(name, None) is not None]
        return httpx.Response(200, json=[{"name": name} for name in gone])

    def _token(self) -> str:
        return f"access-token-{self.sign_ins}"

    def _sign_in(self, request: httpx.Request) -> httpx.Response:
        assert request.url.params["grant_type"] == "password"
        given = json.loads(request.content)
        if self.refuse_sign_in or given != {"email": EMAIL, "password": PASSWORD}:
            message = f"{given['email']} may not sign in"
            return httpx.Response(400, json={"code": "invalid_credentials", "msg": message})
        self.sign_ins += 1
        body = {"access_token": self._token(), "expires_in": self.token_seconds}
        return httpx.Response(200, json=body)

    def _list(self, prefix: str) -> httpx.Response:
        names = [key.removeprefix(prefix) for key in sorted(self.objects) if key.startswith(prefix)]
        listed = [{"name": name, "created_at": "2026-12-20T09:21:55.726Z"} for name in names]
        return httpx.Response(200, json={"objects": listed, "hasNext": False})
