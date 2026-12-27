"""`purge-backups` removes what the vault shows it. Which backups those are is the vault's rule
(`tests/db/test_vault_rules.py`)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from contextlib import nullcontext
from typing import cast

import pytest
from tests.vault_fake import VAULT_URL, FakeVault, vault_settings

from app.config import Settings, VaultSettings
from app.config.clock import utc_now
from app.db.pool import Pool
from app.jobs import purge_backups as module
from app.jobs.runner import JobContext
from app.storage import BackupBucket
from app.storage.vault import VaultSession

OLD = "backups/20261201T210700Z-b1.dump.sealed"

type Purge = Callable[..., dict[str, int]]


@pytest.fixture
def vault() -> FakeVault:
    return FakeVault(objects={OLD: b"sealed", "deletion-ledger/kept": b"{}"})


@pytest.fixture
def purge(vault: FakeVault, monkeypatch: pytest.MonkeyPatch) -> Purge:
    http = vault.client()
    bucket = BackupBucket(VAULT_URL, VaultSession(vault_settings(), http, utc_now).headers, http)

    def open_bucket(given: VaultSettings) -> nullcontext[BackupBucket]:
        assert given == vault_settings()
        return nullcontext(bucket)

    monkeypatch.setattr(module, "open_backups", open_bucket)

    def run(*, dry_run: bool = False, vault: VaultSettings | None = None) -> dict[str, int]:
        settings = Settings.placeholder().model_copy(update={"vault": vault or vault_settings()})
        counts: Counter[str] = Counter()
        no_pool = cast(Pool, None)  # the job never uses the database
        module.purge_backups(JobContext(settings, no_pool, utc_now, dry_run, 500), counts)
        return dict(counts)

    return run


def test_purge_backups_removes_what_the_vault_lists(purge: Purge, vault: FakeVault) -> None:
    assert purge() == {"removed": 1}
    assert list(vault.objects) == ["deletion-ledger/kept"]
    assert purge() == {"removed": 0}


def test_a_dry_run_only_counts(purge: Purge, vault: FakeVault) -> None:
    assert purge(dry_run=True) == {"would_remove": 1}
    assert OLD in vault.objects


def test_a_backup_that_was_not_removed_is_failed(
    purge: Purge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(BackupBucket, "remove", lambda _self, _names: 0)
    assert purge() == {"removed": 0, "failed": 1}


def test_an_object_of_another_name_stops_the_purge(purge: Purge, vault: FakeVault) -> None:
    """Only backups belong there. Something else wrote to the bucket: nothing is removed."""
    vault.objects["backups/other"] = b"x"
    with pytest.raises(ValueError, match="a backup's name") as refused:
        purge()
    assert "other" not in str(refused.value)
    assert OLD in vault.objects


def test_the_local_stack_has_nothing_to_purge() -> None:
    counts: Counter[str] = Counter()
    context = JobContext(Settings.placeholder(), cast(Pool, None), utc_now, False, 500)
    module.purge_backups(context, counts)
    assert not counts
