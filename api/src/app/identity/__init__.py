"""Who a request or a job acts for, with no dependency on the HTTP layer (spec 7.9, 7.11).

- ``caller``: ``Caller``, the verified claims of a signed-in user (``as_user`` runs as them).
- ``subject``: ``normalise_email``, ``subject_hash`` and ``subject_hashes``, the pseudonymous
  HMAC of an email under the active key or under every key of the ring.
- ``auth_admin``: ``AuthAdminClient``, the account's email as Supabase Auth holds it.
"""

from app.identity.auth_admin import AuthAdminClient, AuthAdminError, open_auth_admin
from app.identity.caller import Caller
from app.identity.subject import normalise_email, subject_hash, subject_hashes

__all__ = [
    "AuthAdminClient",
    "AuthAdminError",
    "Caller",
    "normalise_email",
    "open_auth_admin",
    "subject_hash",
    "subject_hashes",
]
