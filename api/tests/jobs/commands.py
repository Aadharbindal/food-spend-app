"""Every `fsa-jobs` command, for the tests that must hold for each one (spec 8, F8): a second
run while the lock is held exits 0, and a run logs no personal data.

To add a command, append a `CommandCase` to `CLI_COMMANDS`:
- its name;
- a `seed` that gives the user some data the command would act on, and returns the command's
  extra arguments (most commands take none);
- a `state` probe that reads back what the command could change for that user (any comparable
  value). A run while the lock is held must leave it equal.

`test_every_registered_command_is_listed` fails until a registered command is listed.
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
# `state(stack, user)` -> what the command could change for the user, for comparison.
type State = Callable[[Stack, TestUser], object]


@dataclass(frozen=True)
class CommandCase:
    command: str
    seed: Seed
    state: State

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


def upload_rows(stack: Stack, user: TestUser) -> object:
    """The user's upload rows: id, status and error code."""
    return admin_rows(
        stack,
        "select id, status::text, error_code::text from public.invoices"
        " where user_id = %s order by id",
        (user.id,),
    )


CLI_COMMANDS: list[CommandCase] = [
    CommandCase("reset-stuck", seed_stuck_upload, upload_rows),
]
