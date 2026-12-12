"""Envelope encryption for stored invoice data (M2 design 7.4, foundation spec 7.4).

- ``envelope``: AES-256-GCM sealing of a blob under a data key, bound to its AAD.
- ``keys``: per-user data keys (DEKs) in ``public.user_keys``, wrapped by a master key from the
  ``INVOICE_MASTER_KEYS`` keyring. Each DEK has its own id (``dek_id``), which the AAD names, so
  re-wrapping a DEK under a new master key changes no AAD.
"""
