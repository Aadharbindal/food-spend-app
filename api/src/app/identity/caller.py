"""Who is calling: the claims of a verified token (``app.api.auth`` does the verifying)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

__all__ = ["Caller"]


@dataclass(frozen=True)
class Caller:
    user_id: uuid.UUID
    # Kept out of repr so a Caller in a traceback or test failure never prints personal data.
    email: str = field(repr=False)
    claims: Mapping[str, object] = field(repr=False)
    issued_at: datetime
