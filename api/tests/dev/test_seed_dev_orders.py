"""The dev seed script: only local, only synthetic, and the invoices it makes parse."""

import json
from collections import Counter
from datetime import date, timedelta

import httpx
import pytest
from tests.dev import seed_dev_orders as seed
from tests.fixtures.synth.generate import build_zomato_invoice, grand_total

from app.config import Settings
from app.parsers.sandbox import parse_pdf_sandboxed

TODAY = date(2026, 12, 23)


@pytest.mark.parametrize("url", ["http://localhost:8000/", "http://127.0.0.1:8000", "http://[::1]"])
def test_local_addresses_are_allowed(url: str) -> None:
    assert seed.require_local(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com",
        "http://localhost.example.com",
        "http://localhost@example.com",
        "http://127.0.0.1.example.com:8000",
        "http://0.0.0.0:8000",
        "localhost:8000",
        "",
    ],
)
def test_any_other_address_is_refused(url: str) -> None:
    with pytest.raises(seed.NotLocal):
        seed.require_local(url)


def test_main_refuses_a_remote_api_before_any_request(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_client(**_: object) -> None:
        raise AssertionError("no request may be made")

    monkeypatch.setattr(seed.httpx, "Client", no_client)
    with pytest.raises(SystemExit) as exited:
        seed.main(
            ["--email", "a@example.com", "--api-url", "https://api.example.com"],
            Settings.placeholder(),
        )
    assert exited.value.code == 2
    assert "localhost" in capsys.readouterr().err


def test_the_orders_differ_and_cover_six_months_without_the_future() -> None:
    invoices = seed.dev_invoices(40, TODAY)
    days = [invoice.ordered_on.date() for invoice in invoices]
    assert len({invoice.order_id for invoice in invoices}) == 40
    assert max(days) == TODAY
    assert TODAY - timedelta(days=seed.DAYS_BACK) <= min(days) < TODAY - timedelta(days=170)
    assert len({(day.year, day.month) for day in days}) >= 6
    assert seed.dev_invoices(40, TODAY) == invoices  # so a second run uploads the same files


def test_a_second_hundred_adds_other_orders() -> None:
    first = seed.dev_invoices(100, TODAY)
    second = seed.dev_invoices(100, TODAY, first=100)
    assert len({invoice.order_id for invoice in [*first, *second]}) == 200
    last = seed.dev_invoices(seed.MAX_COUNT, TODAY, first=seed.MAX_FIRST)[-1]
    assert len(last.order_id) == len(first[0].order_id)


@pytest.mark.parametrize(
    ("option", "value"), [("--count", "0"), ("--count", "101"), ("--first", "901")]
)
def test_a_number_out_of_range_is_refused(option: str, value: str) -> None:
    with pytest.raises(SystemExit) as exited:
        seed.main(["--email", "a@example.com", option, value], Settings.placeholder())
    assert exited.value.code == 2


@pytest.mark.parametrize(
    ("index", "status"),
    [(0, "parsed"), (1, "parsed"), (3, "parsed"), (seed.SKEW_EVERY - 1, "needs_review")],
)
def test_the_real_parser_reads_them(index: int, status: str) -> None:
    invoice = seed.dev_invoices(40, TODAY)[index]
    outcome = parse_pdf_sandboxed(build_zomato_invoice(invoice))
    assert outcome.status == status
    assert outcome.invoice is not None
    if status == "parsed":
        assert outcome.invoice.grand_total == grand_total(invoice)


def _transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.endswith("/admin/users"):
            return httpx.Response(200, json={"users": [{"email": "a@example.com"}]})
        if path.endswith("/admin/generate_link"):
            return httpx.Response(200, json={"hashed_token": "hash"})
        if path.endswith("/verify"):
            assert json.loads(request.content) == {"type": "magiclink", "token_hash": "hash"}
            return httpx.Response(200, json={"access_token": "token"})
        duplicate = request.content in [each.content for each in requests[:-1]]
        return httpx.Response(200, json={"status": "parsed", "duplicate": duplicate})

    return httpx.MockTransport(answer)


def test_it_signs_in_an_existing_user_only() -> None:
    requests: list[httpx.Request] = []
    with httpx.Client(base_url="http://127.0.0.1", transport=_transport(requests)) as client:
        assert seed.sign_in(client, "A@example.com") == "token"
        requests.clear()
        with pytest.raises(LookupError):
            seed.sign_in(client, "nobody@example.com")
    assert [request.method for request in requests] == ["GET"]


def test_it_uploads_each_invoice_under_a_plain_name() -> None:
    requests: list[httpx.Request] = []
    with httpx.Client(base_url="http://127.0.0.1", transport=_transport(requests)) as client:
        results = seed.upload_all(client, seed.dev_invoices(3, TODAY))
    assert results == Counter({"parsed": 3})
    assert all(b'filename="invoice.pdf"' in request.content for request in requests)
