"""Fills a local account with orders: synthetic invoices uploaded through the local API.

    cd api && uv run python tests/dev/seed_dev_orders.py --email <test user> --count 40

For looking at the app with real-sized data. The user must have signed in and accepted the
privacy notice in the app once. The invoices come from the tests' generator, spread over the last
six months; running it again on the same day changes nothing (the API knows the files). For more
than one hour's worth, run it again an hour later with ``--first 100``, then ``--first 200``, ...

Local only: it signs in as the user with the service role key of ``api/.env``, so it refuses to
run unless both the API and Supabase are on this machine.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx

# Run as a file, Python only looks for modules next to it: add api/, as pytest does.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.fixtures.synth.generate import (  # noqa: E402
    PACKAGING,
    SynthInvoice,
    SynthItem,
    SynthMerchant,
    build_zomato_invoice,
    ist_date,
)

from app.config import Settings, get_settings  # noqa: E402
from app.parsers.timeutil import IST  # noqa: E402

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
DAYS_BACK = 180
MAX_COUNT = 100  # one hour's uploads are capped at 120 (BUCKETS in app/db/rate_limit.py)
MAX_FIRST = 900  # an order ID has room for three digits of the index
TIMEOUT_SECONDS = 60
# Every so many orders one does not add up, so it needs a review in the app.
SKEW_EVERY = 13
SKEW_PAISE = 5000

# No word of the generator's customer ("Demo Person"): the parser withholds such a name.
MERCHANTS = (
    SynthMerchant(name="Test Dum House", gstin="08DEVAA0001A1Z5", fssai="10000000000001"),
    SynthMerchant(name="Sample Dosa Corner", gstin="08DEVAA0002A1Z5", fssai="10000000000002"),
    SynthMerchant(
        name="Sample Pizza Oven",
        gstin="08DEVAA0003A1Z5",
        fssai="10000000000003",
        address="3 Sample Road, Udaipur",
        city="Udaipur",
    ),
    SynthMerchant(
        name="The Very Long Named Sample Kitchen of Test Nagar",
        gstin=None,
        fssai="10000000000004",
        state=None,
    ),
)
# What each merchant sells: name, price (paise) and variant. One dish has no photo in the app.
MENUS: tuple[tuple[tuple[str, int, str | None], ...], ...] = (
    (("Chicken Dum Biryani", 32000, "Half"), ("Butter Naan", 4900, None)),
    (("Masala Dosa", 14000, None), ("Filter Coffee", 6000, None)),
    (("Margherita Pizza", 39900, "Medium"), ("Cold Coffee", 15900, None)),
    (("Kitchen 42 Special", 21000, None), ("Paneer Butter Masala", 28900, None)),
)


class NotLocal(ValueError):
    """The address is not on this machine."""


def require_local(url: str) -> str:
    """``url`` without a trailing slash; raises ``NotLocal`` unless its host is this machine."""
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in LOCAL_HOSTS:
        raise NotLocal("only an http:// address on localhost is allowed")
    return url.rstrip("/")


def dev_invoices(count: int, today: date, first: int = 0) -> list[SynthInvoice]:
    """``count`` different orders, newest first, evenly spread over the last six months. They are
    numbered from ``first``, so runs with other numbers add other orders."""
    return [
        _dev_invoice(first + index, today - timedelta(days=index * DAYS_BACK // count))
        for index in range(count)
    ]


def _dev_invoice(index: int, day: date) -> SynthInvoice:
    main, side = MENUS[index % len(MENUS)]
    quantity = 1 + index % 3
    items = [SynthItem(main[0], quantity, main[1] * quantity, variant=main[2])]
    if index % 2:
        items.append(SynthItem(side[0], 2, side[1] * 2, discount=side[1], variant=side[2]))
    return SynthInvoice(
        order_id=f"9{day:%y%m%d}{index:03}",
        ordered_on=ist_date(day.year, day.month, day.day),
        items=tuple(items),
        charges=(PACKAGING,) if index % 3 else (),
        merchant=MERCHANTS[index % len(MERCHANTS)],
        first_row_total_skew=SKEW_PAISE if index % SKEW_EVERY == SKEW_EVERY - 1 else 0,
    )


def sign_in(auth: httpx.Client, email: str) -> str:
    """An access token of the user, through a sign-in link that is made and used here. Raises
    ``LookupError`` for an email nobody has: making a link would create that user."""
    users = auth.get("/admin/users", params={"per_page": 1000}).raise_for_status().json()["users"]
    if email.lower() not in {str(user.get("email", "")).lower() for user in users}:
        raise LookupError("no local user has this email: sign in with it in the app first")
    link = auth.post("/admin/generate_link", json={"type": "magiclink", "email": email})
    token_hash = link.raise_for_status().json()["hashed_token"]
    session = auth.post("/verify", json={"type": "magiclink", "token_hash": token_hash})
    return str(session.raise_for_status().json()["access_token"])


def upload_all(api: httpx.Client, invoices: list[SynthInvoice]) -> Counter[str]:
    """Uploads every invoice; how many ended in each status. Stops at the first refusal."""
    results: Counter[str] = Counter()
    for invoice in invoices:
        pdf = build_zomato_invoice(invoice)
        response = api.post("/v1/invoices", files={"file": ("invoice.pdf", pdf, "application/pdf")})
        body = response.raise_for_status().json()
        results["already there" if body["duplicate"] else body["status"]] += 1
    return results


def _between(low: int, high: int) -> Callable[[str], int]:
    def number(text: str) -> int:
        if not low <= int(text) <= high:
            raise argparse.ArgumentTypeError(f"must be from {low} to {high}")
        return int(text)

    return number


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fill a local account with synthetic orders.")
    parser.add_argument("--email", required=True, help="an account of the local stack")
    parser.add_argument("--count", type=_between(1, MAX_COUNT), default=40)
    parser.add_argument(
        "--first", type=_between(0, MAX_FIRST), default=0, help="the first order's number"
    )
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    try:
        api_url = require_local(args.api_url)
        supabase_url = require_local(str(settings.supabase_url))
    except NotLocal as error:
        parser.error(str(error))  # exits with 2

    key = settings.supabase_service_role_key.get_secret_value()
    auth_headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        with httpx.Client(
            base_url=f"{supabase_url}/auth/v1", headers=auth_headers, timeout=TIMEOUT_SECONDS
        ) as auth:
            token = sign_in(auth, args.email)
        api_headers = {
            "Authorization": f"Bearer {token}",
            "X-App-Version": settings.min_app_version,
        }
        with httpx.Client(base_url=api_url, headers=api_headers, timeout=TIMEOUT_SECONDS) as api:
            today = datetime.now(IST).date()
            results = upload_all(api, dev_invoices(args.count, today, args.first))
    except LookupError as error:
        print(error, file=sys.stderr)
        return 1
    except httpx.HTTPStatusError as error:
        # Only the path and the status: a body or a header could hold a token.
        print(f"{error.request.url.path}: HTTP {error.response.status_code}", file=sys.stderr)
        return 1
    except httpx.TransportError:
        print("the local API or Supabase does not answer: are both running?", file=sys.stderr)
        return 1
    print(", ".join(f"{status}: {count}" for status, count in sorted(results.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
