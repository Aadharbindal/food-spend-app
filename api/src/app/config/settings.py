"""Runtime configuration, read from the environment and ``api/.env``.

Every secret is required: the app refuses to start rather than run half-configured. Key maps
(``INVOICE_MASTER_KEYS``, ``CONSENT_HMAC_KEYS``) are JSON objects of key id to a base64
32-byte key, e.g. ``{"m1": "<base64>"}``; ``api/.env.example`` shows how to generate one.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, Literal, Self

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

from app.config.version import parse_version
from app.parsers.limits import PARSE_TIMEOUT_SECONDS

__all__ = [
    "ENV_FILE",
    "KEY_BYTES",
    "SETTINGS_ERRORS",
    "SHA256_HEX",
    "InboundEmailSettings",
    "Settings",
    "VaultSettings",
    "check_key_map",
    "get_settings",
    "key_bytes",
    "verifies_the_server",
]

# api/.env, found from this file so the working directory does not matter.
ENV_FILE: Path | None = Path(__file__).resolve().parents[3] / ".env"
KEY_BYTES = 32
SHA256_HEX = re.compile(r"[0-9a-f]{64}")
# What settings that do not load raise; the second when a key map is not JSON at all.
SETTINGS_ERRORS = (ValidationError, SettingsError)


def _default_jwt_issuer(validated: dict[str, Any]) -> str:
    """Supabase Auth issues tokens as ``<project url>/auth/v1``."""
    supabase_url = str(validated.get("supabase_url", "")).rstrip("/")
    return f"{supabase_url}/auth/v1"


def key_bytes(keys: Mapping[str, SecretStr], kid: str) -> bytes:
    """The raw bytes of key ``kid`` in a key map. Raises ``ValueError`` (without the key) unless
    it is strict base64 for exactly ``KEY_BYTES`` bytes; settings validation calls this for
    every key, so later calls on loaded settings succeed."""
    try:
        raw = base64.b64decode(keys[kid].get_secret_value(), validate=True)
    except binascii.Error:
        raw = b""
    if len(raw) != KEY_BYTES:
        raise ValueError("not base64 for a key of the right length")
    return raw


def check_key_map(name: str, keys: dict[str, SecretStr], active_name: str, active_kid: str) -> None:
    """The active kid must exist and every key must be base64 for exactly 32 bytes.

    Messages name the setting and key id only, never the key itself.
    """
    if active_kid not in keys:
        raise ValueError(f"{active_name} is not a key id in {name}")
    for kid in keys:
        try:
            key_bytes(keys, kid)
        except ValueError:
            raise ValueError(
                f"{name}[{kid}] must be base64 for exactly {KEY_BYTES} bytes"
            ) from None


def verifies_the_server(database_url: SecretStr) -> bool:
    """Whether the connection checks the database server's certificate and name."""
    try:
        return conninfo_to_dict(database_url.get_secret_value()).get("sslmode") == "verify-full"
    except ProgrammingError:  # malformed; its message could quote the password
        return False


class VaultSettings(BaseModel):
    """One program's user in the vault, the second Supabase project (``app.storage.vault``)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    url: AnyHttpUrl
    publishable_key: SecretStr
    email: str = Field(min_length=3, repr=False)
    password: SecretStr


class InboundEmailSettings(BaseModel):
    """The service that receives order emails for us (``app.api.inbound_mail``)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    # Our address there. Each account gets a word of its own in it, after a "+".
    address: str = Field(pattern=r"^[a-z0-9.]{1,37}@[a-z0-9.-]+$", repr=False)
    # What the service sends as its Authorization header, in full.
    authorization: SecretStr = Field(min_length=32)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",  # api/.env may hold variables for other tools
        # A validation error must never print a secret it was given.
        hide_input_in_errors=True,
    )

    # Where this runs. The container image sets "hosted", which turns unsafe settings into
    # start-up errors (`_check_hosted`); "local" is a developer's machine or CI.
    deployment: Literal["local", "hosted"] = "local"
    database_url: SecretStr
    supabase_url: AnyHttpUrl
    supabase_service_role_key: SecretStr
    jwt_issuer: str = Field(default_factory=_default_jwt_issuer)
    invoice_master_keys: dict[str, SecretStr]
    active_master_kid: str
    consent_hmac_keys: dict[str, SecretStr]
    active_hmac_kid: str
    consent_notice_version: str
    consent_notice_sha256: str
    min_app_version: str
    max_concurrent_parses: int = Field(default=2, ge=1)
    # Uploads that may wait for a parse slot; one more is refused (429) before it claims a row.
    max_waiting_parses: int = Field(default=6, ge=0)
    stale_processing_seconds: int = Field(default=120, ge=1)
    # The sandbox stops a parse that takes longer. A slow hosted CPU needs more than the default.
    parse_timeout_seconds: int = Field(default=PARSE_TIMEOUT_SECONDS, ge=1)
    # How far back a database backup or point-in-time restore can rewind (the provider's value
    # is documented at M4). Deletion-ledger entries are kept this many days plus 30, so every
    # account a restore could bring back is deleted again (`fsa-jobs replay-deletions`).
    backup_window_days: int = Field(default=7, ge=0)
    # Where the deletion ledger is kept: another Supabase project, so that a restore of this one
    # cannot rewind it. None: the local stack's own `deletion-ledger` bucket.
    vault: VaultSettings | None = None
    # None: orders by email are switched off here.
    inbound_email: InboundEmailSettings | None = None
    # The commit the image was built from, which the image sets. Empty: not a deployed build.
    release: str = ""
    # Serve /docs, /redoc and /openapi.json. Local development only: anywhere else they would
    # map the whole API for anyone. `fsa-api-openapi` renders the schema either way.
    expose_api_docs: bool = False

    @model_validator(mode="after")
    def _check(self) -> Self:
        check_key_map(
            "invoice_master_keys",
            self.invoice_master_keys,
            "active_master_kid",
            self.active_master_kid,
        )
        check_key_map(
            "consent_hmac_keys", self.consent_hmac_keys, "active_hmac_kid", self.active_hmac_kid
        )
        if not SHA256_HEX.fullmatch(self.consent_notice_sha256):
            raise ValueError("consent_notice_sha256 must be 64 lowercase hex characters")
        if parse_version(self.min_app_version) is None:
            raise ValueError("min_app_version must be MAJOR.MINOR.PATCH")
        if self.longest_parse_wait_seconds() >= self.stale_processing_seconds:
            raise ValueError(
                "stale_processing_seconds must exceed the longest parse wait, "
                "(max_waiting_parses / max_concurrent_parses + 1) x the parse timeout: a "
                "queued upload's row must not look abandoned while it waits"
            )
        if self.deployment == "hosted":
            self._check_hosted()
        return self

    def _check_hosted(self) -> None:
        """Refuses what is only acceptable on a developer's machine. Messages name the setting,
        never its value."""
        if self.supabase_url.scheme != "https":
            raise ValueError("supabase_url must be https on a hosted deployment")
        if not verifies_the_server(self.database_url):
            raise ValueError("database_url must set sslmode=verify-full on a hosted deployment")
        if self.vault is None:
            raise ValueError("vault is required on a hosted deployment")
        if self.vault.url.scheme != "https":
            raise ValueError("vault must be reached over https on a hosted deployment")
        if self.vault.url.host == self.supabase_url.host:
            raise ValueError("vault must be another project than supabase_url")
        if self.expose_api_docs:
            raise ValueError("expose_api_docs must be off on a hosted deployment")
        # A worker needs a moment to protect itself (`app.parsers.isolation`). With no second
        # worker beside it, nobody is there to use that moment.
        if self.max_concurrent_parses != 1:
            raise ValueError("max_concurrent_parses must be 1 on a hosted deployment")

    def longest_parse_wait_seconds(self) -> float:
        """How long the last queued upload can take to finish parsing: the queue ahead of it
        drains ``max_concurrent_parses`` at a time, each parse at most ``parse_timeout_seconds``."""
        rounds = self.max_waiting_parses / self.max_concurrent_parses + 1
        return rounds * self.parse_timeout_seconds

    @classmethod
    def placeholder(cls) -> Settings:
        """Valid settings holding no secret, for tests and for generating the OpenAPI document.

        Never used to serve requests: the keys are all zero bytes and nothing is reachable.
        """
        zero_key = base64.b64encode(bytes(KEY_BYTES)).decode()
        return cls(
            _env_file=None,  # pyright: ignore[reportCallIssue] - pydantic-settings init option
            database_url=SecretStr("postgresql://placeholder@127.0.0.1:1/placeholder"),
            supabase_url=AnyHttpUrl("http://127.0.0.1:1"),
            supabase_service_role_key=SecretStr("placeholder"),
            invoice_master_keys={"placeholder": SecretStr(zero_key)},
            active_master_kid="placeholder",
            consent_hmac_keys={"placeholder": SecretStr(zero_key)},
            active_hmac_kid="placeholder",
            consent_notice_version="placeholder",
            consent_notice_sha256="0" * 64,
            min_app_version="0.0.0",
            max_concurrent_parses=2,
            max_waiting_parses=6,
            stale_processing_seconds=120,
        )


@cache
def get_settings() -> Settings:
    """The process settings, loaded once. Raises if any secret is missing or malformed."""
    return Settings(_env_file=ENV_FILE)  # pyright: ignore[reportCallIssue]
