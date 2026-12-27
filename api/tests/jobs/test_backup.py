"""`fsa-backup`: a dump that holds everyone's data, sealed before it leaves the process.

`pg_dump` stands in as a small Python program, except in the db test, which runs the real one in
the local stack's database container (a laptop has none) with the arguments the module builds."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError
from tests.db_harness import MakeUser, Stack, connect_as_api, give_consent
from tests.order_support import COMBINED, ingested_order, new_order_id, outcome_of
from tests.vault_fake import EMAIL, VAULT_URL, FakeVault, vault_settings
from tests.vault_fake import PASSWORD as VAULT_PASSWORD
from typer.testing import CliRunner, Result

from app.config import Settings, VaultSettings, key_bytes
from app.config.clock import utc_now
from app.crypto import envelope
from app.jobs import backup
from app.jobs.backup import BackupSettings, DumpError, dump_database, take_backup
from app.storage import BackupBucket
from app.storage.vault import VaultSession

API_DIR = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 27, 21, 30, tzinfo=UTC)
NAME = "20261227T213000Z-b1.dump.sealed"
OBJECT = f"backups/{NAME}"
PASSWORD = "Secret-Password"  # noqa: S105 - made up
KEY = base64.b64encode(os.urandom(32)).decode()

type FakeDump = Callable[[str], None]


@pytest.fixture
def settings() -> BackupSettings:
    return BackupSettings(
        _env_file=None,  # pyright: ignore[reportCallIssue] - pydantic-settings init option
        database_url=SecretStr(f"postgresql://backup:{PASSWORD}@db.example.test:5432/postgres"),
        backup_keys={"b1": SecretStr(KEY)},
        active_backup_kid="b1",
        vault=vault_settings(),
    )


@pytest.fixture
def vault() -> FakeVault:
    return FakeVault()


@pytest.fixture
def bucket(vault: FakeVault) -> BackupBucket:
    http = vault.client()
    return BackupBucket(VAULT_URL, VaultSession(vault_settings(), http, utc_now).headers, http)


@pytest.fixture
def fake_dump(monkeypatch: pytest.MonkeyPatch) -> FakeDump:
    """`fake_dump(code)`: that Python code runs in place of `pg_dump`."""

    def install(code: str) -> None:
        monkeypatch.setattr(backup, "PG_DUMP", (sys.executable, "-c", code))

    return install


PRINT_DUMP = "import sys; sys.stdout.buffer.write(b'PGDMP private rows')"


# --- the dump ------------------------------------------------------------------------------


def test_the_password_is_not_in_the_arguments(
    settings: BackupSettings, fake_dump: FakeDump
) -> None:
    fake_dump("import os, sys; print(os.environ['PGPASSWORD'], sys.argv[1:])")
    output = dump_database(settings.database_url).decode()
    password, arguments = output.split(" ", 1)
    assert password == PASSWORD
    assert PASSWORD not in arguments
    assert "--no-password" in arguments
    assert "--role=fsa_backup" in arguments
    assert "host=db.example.test" in arguments


def test_the_dump_program_is_given_no_backup_key(
    settings: BackupSettings, fake_dump: FakeDump, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("BACKUP_KEYS", "DATABASE_URL"):
        monkeypatch.setenv(name, "in-the-environment")
    fake_dump("import os; print([n for n in os.environ if n in ('BACKUP_KEYS', 'DATABASE_URL')])")
    assert dump_database(settings.database_url).strip() == b"[]"


@pytest.mark.parametrize(
    "code",
    [
        "import sys; print('half a dump'); sys.exit(1)",
        "pass",  # exits 0 with nothing: never a backup
    ],
)
def test_a_failed_dump_uploads_nothing(
    settings: BackupSettings,
    fake_dump: FakeDump,
    bucket: BackupBucket,
    vault: FakeVault,
    code: str,
) -> None:
    fake_dump(code)
    with pytest.raises(DumpError):
        take_backup(settings, bucket, NOW)
    assert vault.requests == []


def test_a_dump_over_the_size_cap_fails(
    settings: BackupSettings, fake_dump: FakeDump, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It fails while the dump still comes: this one never ends by itself."""
    assert backup.MAX_DUMP_BYTES == 45 * 1024 * 1024  # sealed, under the free plan's 50 MB a file
    monkeypatch.setattr(backup, "MAX_DUMP_BYTES", 100_000)
    fake_dump("import sys\nwhile True: sys.stdout.buffer.write(b'x' * 65536)")
    with pytest.raises(DumpError):
        dump_database(settings.database_url)


def test_a_missing_pg_dump_is_a_dump_error(
    settings: BackupSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup, "PG_DUMP", ("no-such-program",))
    with pytest.raises(DumpError):
        dump_database(settings.database_url)


# --- sealing and opening -------------------------------------------------------------------


def test_a_backup_is_sealed_and_named_for_its_time_and_key(
    settings: BackupSettings, fake_dump: FakeDump, bucket: BackupBucket, vault: FakeVault
) -> None:
    fake_dump(PRINT_DUMP)
    take_backup(settings, bucket, NOW)
    assert list(vault.objects) == [OBJECT]
    assert b"private rows" not in vault.objects[OBJECT]


def test_a_name_already_taken_is_a_failure(
    settings: BackupSettings, fake_dump: FakeDump, bucket: BackupBucket, vault: FakeVault
) -> None:
    fake_dump(PRINT_DUMP)
    vault.objects[OBJECT] = b"older"
    with pytest.raises(DumpError):
        take_backup(settings, bucket, NOW)
    assert vault.objects[OBJECT] == b"older"


def _sealed_file(folder: Path, name: str = NAME) -> Path:
    path = folder / name
    raw = key_bytes({"b1": SecretStr(KEY)}, "b1")
    path.write_bytes(envelope.seal(raw, b"PGDMP private rows", f"backup|{NAME}".encode()))
    return path


def _open(sealed: Path, out: Path, folder: Path, key: str = KEY) -> Result:
    """`fsa-backup open` with an env file that holds only the keys, as on the owner's laptop."""
    env_file = folder / ".env.backup"
    env_file.write_text(f'BACKUP_KEYS={{"b1": "{key}"}}\n', encoding="utf-8")
    return CliRunner().invoke(
        backup.app, ["open", str(sealed), "--out", str(out), "--env-file", str(env_file)]
    )


def test_a_backup_opens_with_its_key_alone(tmp_path: Path) -> None:
    out = tmp_path / "opened.dump"
    result = _open(_sealed_file(tmp_path), out, tmp_path)
    assert (result.exit_code, out.read_bytes()) == (0, b"PGDMP private rows")


@pytest.mark.parametrize(
    "name",
    [
        "20261226T213000Z-b1.dump.sealed",  # an older backup's name
        "20261227T213000Z-b2.dump.sealed",  # a key we do not hold
        "renamed.sealed",
    ],
)
def test_a_backup_opens_only_under_its_own_name(tmp_path: Path, name: str) -> None:
    out = tmp_path / "opened.dump"
    result = _open(_sealed_file(tmp_path, name), out, tmp_path)
    assert (result.exit_code, out.exists()) == (1, False)


def test_open_never_overwrites_a_file(tmp_path: Path) -> None:
    out = tmp_path / "opened.dump"
    out.write_bytes(b"mine")
    result = _open(_sealed_file(tmp_path), out, tmp_path)
    assert (result.exit_code, out.read_bytes()) == (1, b"mine")


# --- the command ---------------------------------------------------------------------------


@pytest.fixture
def run_backup(
    monkeypatch: pytest.MonkeyPatch, settings: BackupSettings, bucket: BackupBucket
) -> Callable[[], Result]:
    def open_bucket(_vault: VaultSettings) -> AbstractContextManager[BackupBucket]:
        return nullcontext(bucket)

    monkeypatch.setattr(backup, "load_settings", lambda _env_file: settings)
    monkeypatch.setattr(backup, "open_backups", open_bucket)
    return lambda: CliRunner().invoke(backup.app, ["run"])


def test_a_run_prints_one_summary_line(
    run_backup: Callable[[], Result], fake_dump: FakeDump
) -> None:
    fake_dump(PRINT_DUMP)
    result = run_backup()
    summary = json.loads(result.stdout)
    assert result.exit_code == 0
    assert (summary["command"], summary["outcome"]) == ("backup", "ok")
    assert summary["counts"] == {"backed_up": 1, "dump_bytes": 18}


def test_nothing_secret_is_printed(
    run_backup: Callable[[], Result],
    fake_dump: FakeDump,
    vault: FakeVault,
    log_output: io.StringIO,
) -> None:
    fake_dump("import os, sys; print(os.environ['PGPASSWORD'], file=sys.stderr); sys.exit(1)")
    failed_dump = run_backup()
    fake_dump(PRINT_DUMP)
    vault.fail_with = 503
    failed_upload = run_backup()
    assert (failed_dump.exit_code, failed_upload.exit_code) == (1, 1)
    assert [json.loads(run.stdout)["outcome"] for run in (failed_dump, failed_upload)] == [
        "error",
        "error",
    ]
    output = failed_dump.output + failed_upload.output + log_output.getvalue()
    for secret in (PASSWORD, KEY, EMAIL, VAULT_PASSWORD, "private rows", "secret-name"):
        assert secret not in output


def test_a_key_map_that_is_not_json_is_a_settings_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """pydantic-settings raises an error of its own for it, not a ValidationError."""
    monkeypatch.setenv("BACKUP_KEYS", "{b1: " + KEY)
    run = CliRunner().invoke(backup.app, ["run", "--env-file", str(tmp_path / "none")])
    opened = _open(_sealed_file(tmp_path), tmp_path / "opened.dump", tmp_path)
    assert (run.exit_code, json.loads(run.stdout)["outcome"]) == (2, "config_error")
    assert opened.exit_code == 2
    assert KEY not in run.output + opened.output


def test_refused_settings_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in BackupSettings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    result = CliRunner().invoke(backup.app, ["run", "--env-file", str(tmp_path / "none")])
    assert (result.exit_code, json.loads(result.stdout)["outcome"]) == (2, "config_error")


# --- the settings --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        ({"active_backup_kid": "b2"}, "active_backup_kid"),
        ({"backup_keys": {"b1": "short"}}, "backup_keys"),
        ({"backup_keys": {"b/1": KEY}, "active_backup_kid": "b/1"}, "backup_keys"),
        ({"vault": None}, "vault"),
        ({"deployment": "hosted"}, "database_url"),
    ],
)
def test_settings_that_are_refused(
    settings: BackupSettings, change: dict[str, object], complaint: str
) -> None:
    with pytest.raises(ValidationError, match=complaint) as caught:
        BackupSettings.model_validate({**settings.model_dump(), **change})
    assert PASSWORD not in str(caught.value)
    assert KEY not in str(caught.value)


def test_the_env_template_lists_every_setting_and_no_other() -> None:
    template = (API_DIR / ".env.backup.example").read_text(encoding="utf-8")
    names = re.findall(r"^#? ?([A-Z0-9_]+)=", template, flags=re.MULTILINE)
    assert {name.lower() for name in names} == set(BackupSettings.model_fields)


# --- against the local stack ---------------------------------------------------------------

DB_CONTAINER = "supabase_db_food-spend-app"
IN_CONTAINER = ("docker", "exec", "-i", "-e", "PGPASSWORD", DB_CONTAINER)


@pytest.mark.db
def test_a_backup_holds_every_users_orders_and_sign_ins(
    stack: Stack,
    stack_settings: Settings,
    make_user: MakeUser,
    settings: BackupSettings,
    bucket: BackupBucket,
    vault: FakeVault,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    template = (API_DIR / ".env.backup.example").read_text(encoding="utf-8")
    [url] = re.findall(r"^DATABASE_URL=(.*)$", template, flags=re.MULTILINE)
    # Inside its own container the database listens on the standard port.
    local = settings.model_copy(
        update={"database_url": SecretStr(url.replace(":54322/", ":5432/"))}
    )
    monkeypatch.setattr(backup, "PG_DUMP", (*IN_CONTAINER, "pg_dump"))
    users = [make_user(), make_user()]
    orders: list[str] = []
    with connect_as_api(stack) as conn:
        for user in users:
            give_consent(stack, stack_settings, user)
            outcome = outcome_of(COMBINED, None, new_order_id())
            orders.append(str(ingested_order(stack, conn, user, outcome)[0]))

    take_backup(local, bucket, NOW)
    [(path, sealed)] = vault.objects.items()
    name = path.removeprefix("backups/")
    (tmp_path / name).write_bytes(sealed)
    out = tmp_path / "opened.dump"
    assert _open(tmp_path / name, out, tmp_path).exit_code == 0

    def rows(schema: str, table: str) -> str:
        restore = (
            "pg_restore",
            "--data-only",
            "--file=-",
            f"--schema={schema}",
            f"--table={table}",
        )
        return subprocess.run(  # noqa: S603 - fixed arguments
            ["docker", "exec", "-i", DB_CONTAINER, *restore],  # noqa: S607 - docker is on the PATH
            input=out.read_bytes(),
            capture_output=True,
            check=True,
        ).stdout.decode()

    order_rows, sign_ins = rows("public", "orders"), rows("auth", "users")
    assert all(order in order_rows for order in orders)
    assert all(str(user.id) in sign_ins for user in users)
