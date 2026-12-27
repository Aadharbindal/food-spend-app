"""``fsa-backup``: our own encrypted backup of the database (M4 design 6.4).

    uv run fsa-backup run                                 # dump, seal, upload
    uv run fsa-backup open <sealed file> --out <file>     # opens a downloaded backup

``run`` streams ``pg_dump`` (the ``fsa_backup`` role, every row of ``public``, ``auth`` and the
migration history) into memory, seals it with AES-256-GCM and stores it in a Google Cloud Storage
bucket whose own rule deletes objects after the backup window. The plain dump is never written to
disk. The object is named ``<UTC time>-<key id>.dump.sealed`` and the seal is bound to that name,
so an older backup cannot be passed off as a newer one.

It is a program of its own, not an ``fsa-jobs`` command: its settings (``.env.backup``) hold a
database login, the backup keys and a bucket, and no key of the app. Like a job it prints one JSON
summary line, logs errors by class only and exits 0, 1 or 2. How to restore: section 5 of
``docs/security/breach-runbook.md``.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Final, Literal, NoReturn, Self

import httpx
import typer
from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import (
    SERVICE_HTTP_TIMEOUT,
    SETTINGS_ERRORS,
    check_key_map,
    key_bytes,
    verifies_the_server,
)
from app.config.clock import utc_now
from app.config.logging import configure_logging
from app.crypto.envelope import DecryptError, open_sealed, seal
from app.jobs.runner import (
    JobSummary,
    Outcome,
    print_summary,
    report_config_error,
    report_run_error,
    seconds_since,
)
from app.storage.google import GoogleBucket, MetadataToken

__all__ = [
    "BackupKeys",
    "BackupSettings",
    "DumpError",
    "app",
    "dump_database",
    "main",
    "open_backup",
    "take_backup",
]

COMMAND: Final = "backup"
# While a dump is sealed, memory holds it and two sealed copies: three times this must fit the job.
MAX_DUMP_BYTES = 256 * 1024 * 1024
_CHUNK_BYTES: Final = 1024 * 1024
# A constant tests replace: its version must be at least the server's (17).
PG_DUMP: tuple[str, ...] = ("pg_dump",)
_DUMP_OPTIONS: Final = (
    "--format=custom",
    "--no-password",  # fail rather than wait for someone to type one
    "--role=fsa_backup",
    "--schema=public",
    "--schema=auth",
    "--schema=supabase_migrations",
)
_KEY_ID: Final = r"[A-Za-z0-9_-]{1,32}"  # it becomes part of an object name
_NAME: Final = re.compile(rf"\d{{8}}T\d{{6}}Z-({_KEY_ID})\.dump\.sealed")


class DumpError(Exception):
    """The backup was not made or could not be opened. The message never holds data or a secret."""


class BackupKeys(BaseSettings):
    """All that opening a backup needs: the key it was sealed with."""

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        extra="ignore",
        # A validation error must never print a secret it was given.
        hide_input_in_errors=True,
    )

    backup_keys: dict[str, SecretStr]

    @model_validator(mode="after")
    def _check_key_ids(self) -> Self:
        if not all(re.fullmatch(_KEY_ID, kid) for kid in self.backup_keys):
            raise ValueError("a key id in backup_keys must be 1-32 letters, digits, - or _")
        return self


class BackupSettings(BackupKeys):
    """What ``run`` needs. ``deployment`` "hosted" requires a verified database connection."""

    deployment: Literal["local", "hosted"] = "local"
    database_url: SecretStr
    active_backup_kid: str
    backup_bucket: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        check_key_map("backup_keys", self.backup_keys, "active_backup_kid", self.active_backup_kid)
        if self.deployment == "hosted" and not verifies_the_server(self.database_url):
            raise ValueError("database_url must set sslmode=verify-full on a hosted deployment")
        return self


def load_settings(env_file: Path) -> BackupSettings:
    return BackupSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue] - pydantic-settings init option


def _connection(database_url: SecretStr) -> tuple[str, str]:
    """The connection string without its password, and the password: other programs can read a
    command's arguments."""
    try:
        parts = conninfo_to_dict(database_url.get_secret_value())
    except ProgrammingError:  # its text could quote the password
        raise DumpError("the database URL is malformed") from None
    password = str(parts.pop("password", None) or "")
    return make_conninfo("", **parts), password


def _dump_environment(password: str) -> dict[str, str]:
    """This process's environment without the settings, plus the password for ``pg_dump``."""
    settings = {name.upper() for name in BackupSettings.model_fields}
    kept = {name: value for name, value in os.environ.items() if name.upper() not in settings}
    return {**kept, "PGPASSWORD": password}


def dump_database(database_url: SecretStr) -> bytes:
    """The whole dump. ``DumpError`` when ``pg_dump`` fails or writes nothing, or when the dump
    passes ``MAX_DUMP_BYTES``. Its stderr is dropped, since it may quote names and rows: run
    ``pg_dump`` by hand to see why it failed."""
    connection, password = _connection(database_url)
    dump = bytearray()
    try:
        with subprocess.Popen(  # noqa: S603 - fixed program and options
            [*PG_DUMP, *_DUMP_OPTIONS, f"--dbname={connection}"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=_dump_environment(password),
        ) as process:
            assert process.stdout is not None  # noqa: S101 - stdout is a pipe
            while chunk := process.stdout.read(_CHUNK_BYTES):
                dump += chunk
                if len(dump) > MAX_DUMP_BYTES:
                    process.kill()
                    raise DumpError("the dump is over the size cap")
    except OSError:
        raise DumpError("pg_dump could not be started") from None
    if process.returncode != 0 or not dump:
        raise DumpError("pg_dump failed")
    return bytes(dump)


def _aad(name: str) -> bytes:
    return f"backup|{name}".encode()


def take_backup(settings: BackupSettings, bucket: GoogleBucket, now: datetime) -> int:
    """Dumps the database, seals the dump and uploads it; answers the dump's size in bytes.
    Nothing is uploaded unless the dump is whole."""
    kid = settings.active_backup_kid
    name = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{kid}.dump.sealed"
    dump = dump_database(settings.database_url)
    sealed = seal(key_bytes(settings.backup_keys, kid), dump, _aad(name))
    if not bucket.put_new(name, sealed, "application/octet-stream"):
        raise DumpError("a backup of this name exists already")
    return len(dump)


def open_backup(sealed: Path, keys: BackupKeys) -> bytes:
    """The dump inside a downloaded backup, whose file keeps the object's name."""
    match = _NAME.fullmatch(sealed.name)
    if match is None:
        raise DumpError("the file must keep the backup's own name")
    kid = match.group(1)
    if kid not in keys.backup_keys:
        raise DumpError(f"BACKUP_KEYS has no key {kid}")
    try:
        return open_sealed(key_bytes(keys.backup_keys, kid), sealed.read_bytes(), _aad(sealed.name))
    except DecryptError:
        raise DumpError("wrong key, a renamed file or a damaged one") from None


@contextmanager
def open_backup_bucket(settings: BackupSettings) -> Generator[GoogleBucket]:
    with httpx.Client(timeout=SERVICE_HTTP_TIMEOUT) as http:
        yield GoogleBucket(settings.backup_bucket, http, MetadataToken(http, utc_now))


# pretty_exceptions_enable=False: typer's rich traceback can print local variables.
app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="The encrypted database backup.",
)

EnvFileOption = Annotated[
    Path, typer.Option("--env-file", help="The backup's settings (api/.env.backup.example).")
]
DEFAULT_ENV_FILE: Final = Path(".env.backup")


def _run(env_file: Path) -> JobSummary:
    started = time.perf_counter()
    try:
        settings = load_settings(env_file)
    except SETTINGS_ERRORS as error:
        return report_config_error(COMMAND, error)
    try:
        with open_backup_bucket(settings) as bucket:
            size = take_backup(settings, bucket, utc_now())
    except Exception as error:  # reported by class only
        return report_run_error(COMMAND, error)
    counts = {"backed_up": 1, "dump_bytes": size}
    summary = JobSummary(COMMAND, Outcome.OK, counts, seconds_since(started))
    print_summary(summary)
    return summary


@app.command("run", help="Dump the database, seal the dump and upload it. Changes no data.")
def _run_command(env_file: EnvFileOption = DEFAULT_ENV_FILE) -> None:
    raise typer.Exit(_run(env_file).exit_code)


def _refuse(message: str, code: int = 1) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(code)


@app.command(
    "open",
    help="Decrypt a downloaded backup into a pg_restore file. The result holds everyone's data in "
    "the clear: delete it when the restore is done.",
)
def _open_command(
    sealed: Annotated[Path, typer.Argument(help="The backup, under the name it was stored by.")],
    out: Annotated[Path, typer.Option("--out", help="The file to write; it must not exist.")],
    env_file: EnvFileOption = DEFAULT_ENV_FILE,
) -> None:
    try:
        keys = BackupKeys(_env_file=env_file)  # pyright: ignore[reportCallIssue] - as above
    except SETTINGS_ERRORS:
        _refuse("The settings hold no usable BACKUP_KEYS.", code=2)
    try:
        dump = open_backup(sealed, keys)
        # Only its owner may read it, and a file that exists is refused, never replaced.
        with open(os.open(out, _NEW_FILE, 0o600), "wb") as file:
            file.write(dump)
    except DumpError as error:
        _refuse(f"The backup could not be opened: {error}.")
    except ValueError:
        _refuse("The key is not base64 for 32 bytes.", code=2)
    except OSError as error:
        _refuse(f"A file could not be read or written: {type(error).__name__}.")


# O_BINARY exists only on Windows, where a file is otherwise opened as text.
_NEW_FILE: Final = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)


def main() -> None:
    """The ``fsa-backup`` console script: JSON logs on stderr, then the typer app."""
    configure_logging()
    app()
