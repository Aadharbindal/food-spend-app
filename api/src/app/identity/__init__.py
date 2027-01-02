"""Who a request or a job acts for, with no dependency on the HTTP layer (spec 7.9, 7.11).

- ``caller``: ``Caller``, the verified claims of a signed-in user (``as_user`` runs as them).
- ``subject``: ``normalise_email``, ``subject_hash`` and ``subject_hashes``, the pseudonymous
  HMAC of an email under the active key or under every key of the ring.
- ``mail_sender``: ``signed_mail``, whose domain signed an email that came in (DKIM).
- ``auth_admin``: ``AuthAdminClient``, whether Supabase Auth has the account (``AuthUser``)
  and its email as Auth holds it.
"""

from app.identity.auth_admin import AuthAdminClient, AuthAdminError, AuthUser, open_auth_admin
from app.identity.caller import Caller
from app.identity.mail_sender import (
    SenderCheckUnavailable,
    SignedMail,
    TxtLookup,
    lookup_txt,
    signed_mail,
)
from app.identity.subject import normalise_email, subject_hash, subject_hashes

__all__ = [
    "AuthAdminClient",
    "AuthAdminError",
    "AuthUser",
    "Caller",
    "SenderCheckUnavailable",
    "SignedMail",
    "TxtLookup",
    "lookup_txt",
    "normalise_email",
    "open_auth_admin",
    "signed_mail",
    "subject_hash",
    "subject_hashes",
]
