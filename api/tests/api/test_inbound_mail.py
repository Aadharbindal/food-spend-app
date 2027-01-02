"""Orders by email: the address the app gives out and the emails that come to it."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from tests.api.support import assert_error, security_event_subjects
from tests.db_harness import Stack, TestUser, admin_rows, auth_headers, tombstone
from tests.fake_clock import FakeClock
from tests.fixtures.synth.build_all import FIXTURE_DIR
from tests.fixtures.synth.swiggy_email import (
    EMAIL_PII_MARKERS,
    SWIGGY_EMAIL_SPECS,
    build_swiggy_message,
)
from tests.mail_support import key_record, signed
from tests.upload_support import Uploader, other_bytes, stored_blobs

from app.api import dependencies, inbound_mail
from app.api.app import create_app
from app.config import InboundEmailSettings, Settings
from app.db.rate_limit import BUCKETS, RateLimit
from app.identity import SenderCheckUnavailable
from app.parsers.pipeline import ErrorCode

pytestmark = pytest.mark.db

ADDRESS_PATH, MAIL_PATH = "/v1/inbound-address", "/v1/inbound-email"
SECRET = "Basic " + "made-up-secret-" * 3
SHARED_ADDRESS = "made.up@mail.example"
EMAIL = SWIGGY_EMAIL_SPECS["swiggy_email"]
BILLS = tuple(
    (FIXTURE_DIR / f"{name}.pdf").read_bytes() for name in ("swiggy_food", "swiggy_platform_fee")
)
CONFIRM_LINK = "https://mail-settings.google.com/mail/vf-%5Bmade-up%5D-abc"


@pytest.fixture
def mail_settings(stack_settings: Settings) -> Settings:
    inbound = InboundEmailSettings(address=SHARED_ADDRESS, authorization=SecretStr(SECRET))
    return stack_settings.model_copy(update={"inbound_email": inbound})


@pytest.fixture
def mail_app(mail_settings: Settings, clock: FakeClock) -> FastAPI:
    app = create_app(mail_settings, clock=clock)
    app.state.txt_lookup = key_record
    return app


@pytest.fixture
def client(mail_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(mail_app) as client:
        yield client


def order_mail(bills: tuple[bytes, ...] = BILLS, domain: str = "swiggy.in") -> bytes:
    raw = build_swiggy_message(EMAIL, bills, sender=f"noreply@{domain}")
    return signed(raw, domain)


def google_mail(link: str = CONFIRM_LINK, sender: str = "forwarding-noreply@google.com") -> bytes:
    raw = (
        f"From: Gmail Team <{sender}>\r\nTo: me@example.com\r\n"
        "Subject: (#1) Gmail Forwarding Confirmation\r\nDate: Sat, 02 Jan 2027 10:00:00 +0530\r\n"
        "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
        f"Please click the link below to confirm:\r\n\r\n{link}\r\n\r\n"
        "To cancel: https://mail-settings.google.com/mail/uf-%5Bmade-up%5D-xyz\r\n"
    )
    return signed(raw.encode(), "google.com")


def make_address(client: TestClient, user: TestUser) -> str:
    response = client.post(ADDRESS_PATH, headers=auth_headers(user))
    assert response.status_code == 201
    return response.json()["address"]


def address_state(client: TestClient, user: TestUser) -> dict[str, Any]:
    response = client.get(ADDRESS_PATH, headers=auth_headers(user))
    assert response.status_code == 200
    return response.json()


def send(
    client: TestClient, to: str, mail: bytes, *, secret: str | None = SECRET, **more: bytes
) -> httpx.Response:
    """The email as the receiving service posts it, with the parts we do not ask for."""
    parts = {"message": mail, "envelope[to]": to.encode(), "envelope[from]": b"x@example.com"}
    headers = {} if secret is None else {"Authorization": secret}
    files = {name: (None, content) for name, content in (parts | more).items()}
    return client.post(MAIL_PATH, files=files, headers=headers)


def files_of(stack: Stack, user: TestUser) -> list[tuple[str, str]]:
    return admin_rows(
        stack,
        "select file_kind::text, status::text from public.invoices where user_id = %s order by 1",
        (user.id,),
    )


def totals_of(stack: Stack, user: TestUser) -> list[tuple[int]]:
    return admin_rows(stack, "select grand_total from public.orders where user_id = %s", (user.id,))


def test_an_order_email_becomes_one_order_with_its_bills(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    assert address_state(client, user)["last_order_at"] is None
    response = send(client, to, order_mail())
    assert (response.status_code, response.content) == (204, b"")
    assert files_of(stack, user) == [("email", "parsed"), ("pdf", "parsed"), ("pdf", "parsed")]
    assert totals_of(stack, user) == [(EMAIL.paid,)]
    assert len(stored_blobs(stack, user)) == 3
    assert address_state(client, user)["last_order_at"] is not None


def test_the_same_email_again_adds_nothing(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    mail = order_mail()
    assert send(client, to, b"Received: by a\r\n" + mail).status_code == 204
    assert send(client, to, b"Received: by b\r\n" + mail).status_code == 204
    assert len(files_of(stack, user)) == 3
    assert len(totals_of(stack, user)) == 1


def test_an_address_in_capitals_is_the_same(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    assert send(client, f"<{to.upper()}>", order_mail(())).status_code == 204
    assert files_of(stack, user) == [("email", "parsed")]


@pytest.mark.parametrize(
    "mail",
    [
        pytest.param(build_swiggy_message(EMAIL, sender="noreply@swiggy.in"), id="not signed"),
        pytest.param(order_mail(()).replace(b"Order ID", b"Order Id"), id="changed"),
        pytest.param(order_mail((), "example.com"), id="another sender"),
        pytest.param(
            signed(
                build_swiggy_message(EMAIL, sender="noreply@swiggy.in").replace(
                    b"order was delivered on time", b"code is 123456"
                ),
                "swiggy.in",
            ),
            id="not about an order",
        ),
        pytest.param(
            signed(
                build_swiggy_message(EMAIL, sender="noreply@swiggy.in"),
                "swiggy.in",
                ("from", "subject", "date"),
            ),
            id="type not signed",
        ),
        pytest.param(order_mail(BILLS * 6), id="too many bills"),
        pytest.param(google_mail("https://example.com/mail/vf-x"), id="a link elsewhere"),
        pytest.param(google_mail(sender="someone@google.com"), id="somebody else at google"),
        pytest.param(b"", id="empty"),
    ],
)
def test_any_other_email_leaves_nothing(
    stack: Stack, client: TestClient, uploader: Uploader, mail: bytes, log_output: io.StringIO
) -> None:
    user = uploader()
    to = make_address(client, user)
    before = address_state(client, user)
    response = send(client, to, mail)
    assert (response.status_code, response.content) == (204, b"")
    assert files_of(stack, user) == []
    assert address_state(client, user) == before
    assert "inbound email dropped" in log_output.getvalue()


def test_gmails_link_is_shown_for_a_day(
    client: TestClient, uploader: Uploader, clock: FakeClock
) -> None:
    user = uploader()
    to = make_address(client, user)
    assert send(client, to, google_mail()).status_code == 204
    assert address_state(client, user)["confirm_url"] == CONFIRM_LINK
    clock.advance(timedelta(days=1))
    # The user's own token has expired by then; what is kept is asked from the same database.
    assert send(client, to, google_mail("nothing")).status_code == 204


def test_only_the_service_may_send(client: TestClient, uploader: Uploader) -> None:
    to = make_address(client, uploader())
    assert_error(send(client, to, order_mail(), secret=None), 401, "unauthorized")
    assert_error(send(client, to, order_mail(), secret=SECRET + "x"), 401, "unauthorized")


@pytest.mark.parametrize(
    "to",
    [SHARED_ADDRESS, "made.up+short@mail.example", f"made.up+{'a' * 26}@mail.example", "é", ""],
)
def test_an_address_that_is_nobodys_is_refused_for_good(client: TestClient, to: str) -> None:
    assert_error(send(client, to, order_mail()), 404, "not_found")


def test_an_old_address_and_a_removed_one_are_nobodys(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    first, second = make_address(client, user), make_address(client, user)
    assert first != second
    assert_error(send(client, first, order_mail(())), 404, "not_found")
    removed = client.delete(ADDRESS_PATH, headers=auth_headers(user))
    assert removed.status_code == 204
    assert client.delete(ADDRESS_PATH, headers=auth_headers(user)).status_code == 204
    assert_error(send(client, second, order_mail(())), 404, "not_found")
    assert address_state(client, user)["created_at"] is None
    assert files_of(stack, user) == []
    assert len(security_event_subjects(stack, "inbound_address_removed", removed)) == 1


def test_an_account_being_deleted_gets_no_orders(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    tombstone(stack, user)
    assert_error(send(client, to, order_mail(())), 404, "not_found")


def test_an_email_waits_until_the_new_notice_is_accepted(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    admin_rows(
        stack,
        "update public.profiles set consent_version = 'older' where id = %s returning id",
        (user.id,),
    )
    assert_error(send(client, to, order_mail(())), 503, "try_later")
    assert files_of(stack, user) == []


def test_over_the_days_limit_the_sender_tries_later(
    client: TestClient, uploader: Uploader, monkeypatch: pytest.MonkeyPatch
) -> None:
    to = make_address(client, uploader())
    one_a_day = {**BUCKETS, "inbound_email": RateLimit(1, timedelta(days=1))}
    monkeypatch.setattr(dependencies, "BUCKETS", one_a_day)
    assert send(client, to, order_mail(())).status_code == 204
    assert_error(send(client, to, order_mail(())), 503, "try_later")


def test_a_dns_that_does_not_answer_is_not_a_refusal(
    mail_app: FastAPI, client: TestClient, uploader: Uploader
) -> None:
    to = make_address(client, uploader())

    def silent(_name: str) -> bytes | None:
        raise SenderCheckUnavailable

    mail_app.state.txt_lookup = silent
    assert_error(send(client, to, order_mail(())), 503, "try_later")


def test_a_bill_that_fails_does_not_keep_the_others_out(
    stack: Stack,
    client: TestClient,
    uploader: Uploader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first bill times out, so the email is asked for again; the second try completes it."""
    user = uploader()
    to = make_address(client, user)
    with monkeypatch.context() as first_try:
        real = inbound_mail.take_file

        async def take(context: Any, user_id: Any, content: bytes, kind: Any) -> Any:
            result = await real(context, user_id, content, kind)
            if content == BILLS[0]:
                return result.model_copy(update={"error_code": ErrorCode.PDF_UNPROCESSABLE})
            return result

        first_try.setattr(inbound_mail, "take_file", take)
        assert_error(send(client, to, order_mail()), 503, "try_later")
        assert len(files_of(stack, user)) == 3
    assert send(client, to, order_mail()).status_code == 204
    assert totals_of(stack, user) == [(EMAIL.paid,)]


def test_an_email_over_the_limit_is_refused(client: TestClient, uploader: Uploader) -> None:
    to = make_address(client, uploader())
    mail = order_mail((b"x" * inbound_mail.MAX_MAIL_BYTES,))
    assert_error(send(client, to, mail), 413, "file_too_large")


def test_a_body_without_the_email_is_refused(client: TestClient) -> None:
    headers = {"Authorization": SECRET}
    response = client.post(MAIL_PATH, files={"message": (None, b"x")}, headers=headers)
    assert_error(response, 422, "validation_error")


def test_logs_and_answers_say_nothing_about_the_user(
    client: TestClient, uploader: Uploader, log_output: io.StringIO
) -> None:
    user = uploader()
    to = make_address(client, user)
    send(client, to, order_mail())
    send(client, to, google_mail())
    send(client, to.replace("+", "+x"), order_mail())
    written = log_output.getvalue()
    assert MAIL_PATH in written
    word = to.partition("+")[2].partition("@")[0]
    for text in (*EMAIL_PII_MARKERS, EMAIL.order_id, EMAIL.merchant.name, word, "vf-", SECRET):
        assert text not in written


def test_a_stored_email_is_sealed_exported_and_not_opened_as_a_pdf(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    to = make_address(client, user)
    send(client, to, order_mail(()))
    [(invoice_id,)] = admin_rows(
        stack, "select id from public.invoices where user_id = %s", (user.id,)
    )
    opened = client.get(f"/v1/invoices/{invoice_id}/pdf", headers=auth_headers(user))
    assert_error(opened, 404, "not_found")
    exported = json.loads(client.get("/v1/me/export", headers=auth_headers(user)).content)
    assert "word_hash" not in json.dumps(exported)
    assert to.partition("+")[2] not in json.dumps(exported)


def test_an_order_is_rebuilt_from_the_stored_email(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    """The same order in two emails: with the first deleted and no snapshot left, the second's
    sealed text is read again."""
    user = uploader()
    to = make_address(client, user)
    later = build_swiggy_message(
        EMAIL, sent="Sun, 08 Nov 2026 06:48:00 +0000", sender="noreply@swiggy.in"
    )
    for mail in (order_mail(()), signed(later, "swiggy.in")):
        assert send(client, to, mail).status_code == 204
    assert files_of(stack, user) == [("email", "parsed")] * 2
    admin_rows(
        stack,
        "delete from public.invoice_snapshots s using public.invoices i"
        " where s.invoice_id = i.id and i.user_id = %s returning s.invoice_id",
        (user.id,),
    )
    [(source,)] = admin_rows(
        stack,
        "select distinct source_invoice_id from public.order_items where user_id = %s",
        (user.id,),
    )
    gone = client.delete(f"/v1/invoices/{source}", headers=auth_headers(user))
    assert gone.status_code == 204
    assert totals_of(stack, user) == [(EMAIL.paid,)]
    assert files_of(stack, user) == [("email", "parsed")]


def test_without_the_service_nothing_is_offered(
    stack_settings: Settings, api_client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    assert stack_settings.inbound_email is None
    assert address_state(api_client, user) == {
        "available": False,
        "created_at": None,
        "last_order_at": None,
        "confirm_url": None,
    }
    assert_error(api_client.post(ADDRESS_PATH, headers=auth_headers(user)), 404, "not_found")
    assert_error(send(api_client, SHARED_ADDRESS, b"x"), 404, "not_found")


def test_making_an_address_is_recorded_and_limited(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    made = client.post(ADDRESS_PATH, headers=auth_headers(user))
    assert made.headers["cache-control"] == "no-store"
    assert len(security_event_subjects(stack, "inbound_address_made", made)) == 1
    assert made.json()["created_at"] == address_state(client, user)["created_at"]
    for _ in range(BUCKETS["inbound_address"].limit - 1):
        make_address(client, user)
    refused = client.post(ADDRESS_PATH, headers=auth_headers(user))
    assert_error(refused, 429, "rate_limited")


@pytest.mark.parametrize(
    "values",
    [
        {"address": "made.up@mail.example", "authorization": "short"},
        {"address": "made.up+word@mail.example", "authorization": SECRET},
        {"address": "", "authorization": SECRET},
    ],
)
def test_settings_that_cannot_work_are_refused(values: dict[str, str]) -> None:
    with pytest.raises(ValidationError) as caught:
        InboundEmailSettings.model_validate(values)
    assert SECRET not in str(caught.value)


def test_other_bytes_of_an_upload_are_still_a_pdf(
    stack: Stack, client: TestClient, uploader: Uploader
) -> None:
    user = uploader()
    response = client.post(
        "/v1/invoices", files={"file": ("a.pdf", other_bytes("x"))}, headers=auth_headers(user)
    )
    assert response.status_code == 201
    assert files_of(stack, user) == [("pdf", "parsed")]
