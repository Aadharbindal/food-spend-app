"""An order email that came in by itself: ``POST /v1/inbound-email`` (orders-by-email design).

The receiving service posts each email as it was sent, with the address it came to. The checks, in
this order, each before anything more of the email is looked at:

1. The service's secret (``require_mail_service``), and the size while the body streams.
2. Whose address it is. A word that is nobody's is a 404, which refuses the email for good.
3. That the account accepted the notice in force, and its limit for the day (``inbound_email``).
4. That the delivery app itself signed it (``signed_mail``) and it says that an order was delivered.
   Any other email is dropped: nothing of it is stored or logged, and the answer is the same as for
   an order. The one exception is Gmail's question whether it may forward to the address: its
   link is kept for a day, for the app to show.

Then the email and every bill attached to it go the way of an uploaded file, one after the other
(``app.api.upload.take_file``): the sandbox, the seal, one ingest transaction each. What is stored
has none of the headers of the way here, so an email that is sent again is the same file again.

Answers: the service refuses the email for a 4xx and asks the sender to try again for a 5xx, and
keeps our answer for 60 days. So whatever may pass is a 503 ``try_later``, and no answer holds
anything about the account or the email.
"""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from email import message_from_bytes, policy
from typing import Final

from fastapi import Request
from fastapi.concurrency import run_in_threadpool

from app.api.dependencies import charge_rate_limit
from app.api.errors import ApiError, ApiErrorCode, error_for, unauthorized
from app.api.multipart import read_parts
from app.api.state import RequestContext, settings_of
from app.api.upload import InvoiceOut, take_file
from app.config import InboundEmailSettings
from app.db.inbound_addresses import account_of_word, keep_confirm_link, note_order
from app.db.rate_limit import UserGone
from app.identity import SenderCheckUnavailable, SignedMail, TxtLookup, signed_mail
from app.parsers.mail import MailFormatError, attached_pdfs
from app.parsers.models import FileKind
from app.parsers.order_mails import ORDER_MAIL_DOMAINS, is_order_subject
from app.parsers.pipeline import ErrorCode

__all__ = ["MAX_MAIL_BYTES", "address_of", "new_word", "require_mail_service", "take_mail"]

logger = logging.getLogger(__name__)

# The service takes at most 512 KB on its free plan; an order email with its bills has half of that.
MAX_MAIL_BYTES: Final = 1024 * 1024
_MESSAGE_PART, _TO_PART = b"message", b"envelope[to]"
_MAX_ADDRESS_BYTES = 1024

# 128 random bits in letters and digits that survive an address being written in capitals.
_WORD_ALPHABET: Final = "abcdefghijklmnopqrstuvwxyz234567"
_WORD_LENGTH: Final = 26
_WORD_IN_ADDRESS: Final = re.compile(rf"\+([{_WORD_ALPHABET}]{{{_WORD_LENGTH}}})@")

_GOOGLE, _GMAIL_ASKS = "google.com", "forwarding-noreply@google.com"
# "vf" confirms; the link that takes the request back says "uf".
_CONFIRM_LINK: Final = re.compile(
    r"https://mail(?:-settings)?\.google\.com/mail/vf-[^\s<>\"]{1,1900}"
)


def require_mail_service(request: Request) -> InboundEmailSettings:
    """Dependency: 404 while orders by email are not set up here, 401 without the secret."""
    settings = settings_of(request).inbound_email
    if settings is None:
        raise error_for(ApiErrorCode.NOT_FOUND)
    sent = request.headers.get("authorization", "").encode()
    if not secrets.compare_digest(sent, settings.authorization.get_secret_value().encode()):
        raise unauthorized()
    return settings


def new_word() -> str:
    return "".join(secrets.choice(_WORD_ALPHABET) for _ in range(_WORD_LENGTH))


def address_of(settings: InboundEmailSettings, word: str) -> str:
    local, _, domain = settings.address.rpartition("@")
    return f"{local}+{word}@{domain}"


async def take_mail(request: Request, lookup: TxtLookup) -> None:
    """Steps 1 (the size) to 4, and the files of an order email (see the module docstring)."""
    context = RequestContext.of(request)
    parts = await read_parts(
        request, {_MESSAGE_PART: MAX_MAIL_BYTES, _TO_PART: _MAX_ADDRESS_BYTES}, others_skipped=True
    )
    user_id = await run_in_threadpool(_account, context, parts[_TO_PART])
    mail = await run_in_threadpool(_check_sender, parts[_MESSAGE_PART], lookup)
    if mail is None:
        return _dropped("not signed by a known sender")
    if mail.domain == _GOOGLE:
        return await run_in_threadpool(_keep_link, context, user_id, mail)
    if not (mail.type_is_signed and is_order_subject(mail.subject)):
        return _dropped("not about a delivered order")
    await _take_files(context, user_id, mail)


def _dropped(reason: str) -> None:
    logger.info("inbound email dropped", extra={"fields": {"reason": reason}})


def _account(context: RequestContext, to: bytes) -> uuid.UUID:
    """Steps 2 and 3: the account the email is for, and one more email counted for it."""
    word = _WORD_IN_ADDRESS.search(to.decode("ascii", errors="replace").lower())
    if word is None:
        raise error_for(ApiErrorCode.NOT_FOUND)
    with context.pool.connection() as conn:
        notice_version = context.settings.consent_notice_version
        account = account_of_word(conn, word.group(1), notice_version)
        if account is None:
            raise error_for(ApiErrorCode.NOT_FOUND)
        if not account.consented:  # once they accept the new notice, the email still comes
            raise error_for(ApiErrorCode.TRY_LATER)
        try:
            charge_rate_limit(conn, account.user_id, "inbound_email")
        except UserGone:
            raise error_for(ApiErrorCode.NOT_FOUND) from None
        except ApiError:  # 429 would refuse the email for good
            raise error_for(ApiErrorCode.TRY_LATER) from None
    return account.user_id


def _check_sender(raw: bytes, lookup: TxtLookup) -> SignedMail | None:
    try:
        return signed_mail(raw, ORDER_MAIL_DOMAINS | {_GOOGLE}, lookup)
    except SenderCheckUnavailable:
        raise error_for(ApiErrorCode.TRY_LATER) from None


def _keep_link(context: RequestContext, user_id: uuid.UUID, mail: SignedMail) -> None:
    link = None
    if mail.sender == _GMAIL_ASKS:
        body = message_from_bytes(mail.content, policy=policy.default).get_body(("plain",))
        link = None if body is None else _CONFIRM_LINK.search(str(body.get_content()))
    if link is None:
        return _dropped("not a question to confirm")
    with context.pool.connection() as conn:
        keep_confirm_link(conn, user_id, link.group(), context.clock())


async def _take_files(context: RequestContext, user_id: uuid.UUID, mail: SignedMail) -> None:
    """The email and its bills, each as a file of its own. One that could not be taken now does not
    keep the others out; the email is asked for again, and what was taken is then known."""
    try:
        bills = attached_pdfs(mail.content)
    except MailFormatError:
        return _dropped("more bills than an order has")
    files = [(mail.content, FileKind.EMAIL), *((bill, FileKind.PDF) for bill in bills)]
    results = [await _take(context, user_id, content, kind) for content, kind in files]
    if any(result is not None and result.order_id is not None for result in results):
        await run_in_threadpool(_note_order, context, user_id)
    if any(result is None for result in results):
        raise error_for(ApiErrorCode.TRY_LATER)


async def _take(
    context: RequestContext, user_id: uuid.UUID, content: bytes, kind: FileKind
) -> InvoiceOut | None:
    """The stored result, or None if the file could not be taken now and may be later."""
    try:
        result = await take_file(context, user_id, content, kind)
    except ApiError:  # a full queue, the same file in another request, or a fault: all may pass
        return None
    return None if result.error_code is ErrorCode.PDF_UNPROCESSABLE else result


def _note_order(context: RequestContext, user_id: uuid.UUID) -> None:
    with context.pool.connection() as conn:
        note_order(conn, user_id, context.clock())
