"""Every `fsa-jobs` command, for the tests that must hold for each one (spec 8, F8): a second
run while the lock is held exits 0, and a run logs no personal data.

To add a command, append a `CommandCase` to `CLI_COMMANDS`: its name, and a `seed` that gives
the user some data the command will act on and returns the command's extra arguments (most
commands take none). `test_every_registered_command_is_listed` fails until it is listed.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from tests.db_harness import Stack, TestUser, admin_rows

# `seed(stack, user, now)` -> the command's extra arguments.
type Seed = Callable[[Stack, TestUser, datetime], list[str]]


@dataclass(frozen=True)
class CommandCase:
    command: str
    seed: Seed

    def __str__(self) -> str:  # the parametrize id
        return self.command


def seed_stuck_upload(stack: Stack, user: TestUser, now: datetime) -> list[str]:
    """An upload row left `processing` a day ago: `reset-stuck` fails it."""
    admin_rows(
        stack,
        "insert into public.invoices (user_id, sha256, status, uploaded_at)"
        " values (%s, %s, 'processing', %s) returning id",
        (user.id, hashlib.sha256(uuid.uuid4().bytes).hexdigest(), now - timedelta(days=1)),
    )
    return []


CLI_COMMANDS: list[CommandCase] = [
    CommandCase("reset-stuck", seed_stuck_upload),
]
