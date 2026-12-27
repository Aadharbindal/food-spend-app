"""Settings load from the environment and refuse to start on a missing or malformed secret."""

import base64
import json
import re
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.config import KEY_BYTES, Settings, get_settings, key_bytes
from app.config import settings as settings_module

KEY = base64.b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.b64encode(bytes(range(32, 64))).decode()

VALID_ENV = {
    "DATABASE_URL": "postgresql://user:pw@127.0.0.1:54322/postgres",
    "SUPABASE_URL": "http://127.0.0.1:54321",
    "SUPABASE_SERVICE_ROLE_KEY": "service-role-placeholder",
    "INVOICE_MASTER_KEYS": json.dumps({"m1": KEY, "m2": OTHER_KEY}),
    "ACTIVE_MASTER_KID": "m2",
    "CONSENT_HMAC_KEYS": json.dumps({"h1": KEY}),
    "ACTIVE_HMAC_KID": "h1",
    "CONSENT_NOTICE_VERSION": "2026-12-01",
    "CONSENT_NOTICE_SHA256": "ab" * 32,
    "MIN_APP_VERSION": "1.2.3",
}

VAULT = {
    "url": "https://vault.example.test",
    "publishable_key": "sb_publishable_x",
    "email": "writer@example.com",
    "password": "vault-secret",
}

# What a hosted deployment changes: every one of these is checked at start-up.
HOSTED_ENV = {
    "DEPLOYMENT": "hosted",
    "DATABASE_URL": "postgresql://user:pw-secret@db.example.test/postgres?sslmode=verify-full",
    "SUPABASE_URL": "https://project.example.test",
    "VAULT": json.dumps(VAULT),
    "MAX_CONCURRENT_PARSES": "1",
    "MAX_WAITING_PARSES": "1",
    "PARSE_TIMEOUT_SECONDS": "45",
}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Sets every variable in VALID_ENV; tests change or delete entries through monkeypatch."""
    for name in (
        "JWT_ISSUER",
        "MAX_CONCURRENT_PARSES",
        "MAX_WAITING_PARSES",
        "STALE_PROCESSING_SECONDS",
        *HOSTED_ENV,
        "EXPOSE_API_DOCS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in VALID_ENV.items():
        monkeypatch.setenv(name, value)
    return VALID_ENV


def load() -> Settings:
    """Settings from the process environment only, never from a developer's api/.env."""
    return Settings(_env_file=None)


def test_loads_every_field_from_the_environment(env: dict[str, str]) -> None:
    loaded = load()
    assert loaded.database_url.get_secret_value() == env["DATABASE_URL"]
    assert loaded.invoice_master_keys["m2"].get_secret_value() == OTHER_KEY
    assert loaded.active_master_kid == "m2"
    assert loaded.consent_hmac_keys["h1"].get_secret_value() == KEY
    assert loaded.min_app_version == "1.2.3"
    assert loaded.max_concurrent_parses == 2
    assert loaded.max_waiting_parses == 6
    assert loaded.stale_processing_seconds == 120
    assert loaded.parse_timeout_seconds == 15


def test_jwt_issuer_defaults_to_the_supabase_auth_url(env: dict[str, str]) -> None:
    assert load().jwt_issuer == "http://127.0.0.1:54321/auth/v1"


def test_jwt_issuer_can_be_set(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_ISSUER", "https://example.test/auth/v1")
    assert load().jwt_issuer == "https://example.test/auth/v1"


def test_missing_secret_fails_startup(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INVOICE_MASTER_KEYS")
    with pytest.raises(ValidationError, match="invoice_master_keys"):
        load()


@pytest.mark.parametrize(
    ("name", "value", "complaint"),
    [
        ("ACTIVE_MASTER_KID", "missing", "active_master_kid"),
        ("ACTIVE_HMAC_KID", "missing", "active_hmac_kid"),
        ("INVOICE_MASTER_KEYS", json.dumps({"m2": base64.b64encode(bytes(16)).decode()}), "m2"),
        ("CONSENT_HMAC_KEYS", json.dumps({"h1": "not base64!"}), "h1"),
        ("CONSENT_NOTICE_SHA256", "AB" * 32, "consent_notice_sha256"),
        ("MIN_APP_VERSION", "1.2", "min_app_version"),
        # The longest parse wait, (6 / 2 + 1) x 15 s = 60 s, must stay under the stale window:
        # otherwise a queued upload's row could be claimed again while it waits.
        ("STALE_PROCESSING_SECONDS", "60", "stale_processing_seconds"),
        ("MAX_WAITING_PARSES", "14", "stale_processing_seconds"),
        ("MAX_WAITING_PARSES", "-1", "max_waiting_parses"),
        ("PARSE_TIMEOUT_SECONDS", "30", "stale_processing_seconds"),
        ("PARSE_TIMEOUT_SECONDS", "0", "parse_timeout_seconds"),
    ],
)
def test_malformed_setting_fails_startup(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch, name: str, value: str, complaint: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=complaint):
        load()


def test_errors_never_show_secret_values(
    env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    short_key = base64.b64encode(b"short secret").decode()
    monkeypatch.setenv("INVOICE_MASTER_KEYS", json.dumps({"m2": short_key}))
    with pytest.raises(ValidationError) as caught:
        load()
    assert short_key not in str(caught.value)
    assert env["DATABASE_URL"] not in str(caught.value)


def test_get_settings_is_cached(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings_module, "ENV_FILE", None)
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("template", [".env.example", ".env.jobs.example"])
def test_env_example_lists_every_setting(template: str) -> None:
    """Every field appears in each env template (the API's and the jobs', which read the same
    Settings), as a line or a commented default."""
    example = (Path(__file__).resolve().parents[2] / template).read_text(encoding="utf-8")
    names = re.findall(r"^#? ?([A-Z0-9_]+)=", example, flags=re.MULTILINE)
    assert {name.lower() for name in names} == set(Settings.model_fields)


def test_placeholder_holds_only_valid_non_secret_values() -> None:
    placeholder = Settings.placeholder()
    assert placeholder.active_master_kid in placeholder.invoice_master_keys
    assert placeholder.jwt_issuer.endswith("/auth/v1")


def test_key_bytes_decodes_a_key_of_the_right_length() -> None:
    raw = bytes(range(KEY_BYTES))
    assert key_bytes({"k": SecretStr(base64.b64encode(raw).decode())}, "k") == raw


@pytest.mark.parametrize(
    "value",
    [
        base64.b64encode(bytes(KEY_BYTES - 1)).decode(),
        base64.b64encode(bytes(KEY_BYTES)).decode().replace("=", "") + "*=",
        "not base64!",
    ],
    ids=["short", "not strict base64", "garbage"],
)
def test_key_bytes_refuses_a_malformed_key_without_showing_it(value: str) -> None:
    with pytest.raises(ValueError, match="base64") as refused:
        key_bytes({"k": SecretStr(value)}, "k")
    assert value.strip() not in str(refused.value)


@pytest.fixture
def hosted_env(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in HOSTED_ENV.items():
        monkeypatch.setenv(name, value)


def test_a_local_deployment_is_the_default(env: dict[str, str]) -> None:
    loaded = load()
    assert loaded.deployment == "local"
    assert loaded.vault is None


def test_hosted_settings_load(hosted_env: None) -> None:
    loaded = load()
    assert loaded.deployment == "hosted"
    # A slow server gets longer for a parse, and still answers before a row looks abandoned.
    assert loaded.parse_timeout_seconds == 45
    assert loaded.longest_parse_wait_seconds() == 90
    assert loaded.vault is not None
    assert loaded.vault.password.get_secret_value() == "vault-secret"


def test_the_jobs_start_with_the_hosted_values_the_deploy_runbook_gives(
    hosted_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The jobs read the API's settings, so `jobs.env` needs its hosted values too."""
    runbook = Path(__file__).resolve().parents[3] / "docs" / "ops" / "deploy-runbook.md"
    text = runbook.read_text(encoding="utf-8").partition("In both env files set")[2]
    given = dict(re.findall(r"`([A-Z_]+)=(\d+)`", text.partition("\n\n")[0]))
    assert set(given) == {"MAX_CONCURRENT_PARSES", "MAX_WAITING_PARSES", "PARSE_TIMEOUT_SECONDS"}
    for name, value in given.items():
        monkeypatch.setenv(name, value)
    assert load().longest_parse_wait_seconds() == 90


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SUPABASE_URL", "http://project.example.test"),
        ("DATABASE_URL", "postgresql://user:pw-secret@db.example.test/postgres"),
        ("DATABASE_URL", "postgresql://user:pw-secret@db.example.test/postgres?sslmode=require"),
        ("DATABASE_URL", "postgresql://user:pw-secret@db.example.test:port/postgres?x=1"),
        ("VAULT", "null"),
        ("VAULT", json.dumps(VAULT | {"url": "http://vault.example.test"})),
        # The same project: a restore would rewind the ledger with the rest.
        ("VAULT", json.dumps(VAULT | {"url": "https://project.example.test"})),
        ("EXPOSE_API_DOCS", "true"),
        ("MAX_CONCURRENT_PARSES", "2"),
    ],
)
def test_hosted_refuses(
    hosted_env: None, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=name.lower()) as error:
        load()
    assert "pw-secret" not in str(error.value)
