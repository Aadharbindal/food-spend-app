"""Who a request or a job acts for, with no dependency on the HTTP layer (spec 7.9, 7.11).

- ``caller``: ``Caller``, the verified claims of a signed-in user (``as_user`` runs as them).
- ``subject``: ``normalise_email`` and ``subject_hash``, the pseudonymous HMAC of an email.
"""

from app.identity.caller import Caller
from app.identity.subject import normalise_email, subject_hash

__all__ = ["Caller", "normalise_email", "subject_hash"]
