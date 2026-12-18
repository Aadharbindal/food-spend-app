# Food Spend Intelligence

**Know exactly what you spend on Zomato and Swiggy, down to the dish, and how much you could save.**

Food-delivery apps show you a list of orders. They don't tell you, for example, how much went on biryani in the last six months, or what one fewer order a week would save in a year. This project turns your own order invoices into that answer, without scraping, without your app password and without storing your address or phone number.

> **Status:** backend in active development. The Zomato invoice parser, the database (with row-level security) and the encrypted upload API are done. Data-rights jobs, the Swiggy parser and the mobile app are next (see [Roadmap](#roadmap)).

---

## What it does today

- **Parses Zomato invoices** (the combined restaurant + platform-fee PDF) into orders, line items, fees, discounts and taxes. Money is stored as integer paise, never floats.
- **Refuses to guess.** Every invoice is cross-checked (item totals, taxes, grand total, rounding). A document that doesn't add up, or has an unexpected layout, goes to review instead of being stored with made-up numbers.
- **Keeps personal data out.** Customer name, address and phone are redacted before anything is stored, and a redacted snapshot is saved only when the redaction is verified.
- **Parses PDFs in a sandbox:** a resource-limited child process with a 15-second timeout, memory and output caps, and process-tree kill.
- **Encrypts every upload:** per-user data keys (AES-256-GCM) wrapped by a master key, stored in a private Supabase Storage bucket.
- **Exposes a small, strict API:** `POST /v1/consent`, `POST /v1/invoices` (idempotent, 5 MiB cap, rate-limited), `GET /v1/health`, with JWT auth against Supabase.

## Why invoices (and not scraping)

Most existing spend trackers log into your Zomato or Swiggy account through browser cookies or an OTP relay. That breaks the platforms' terms of service and asks users to hand over their session. This app only reads **invoices the user chooses to upload**, which keeps it on the right side of the platforms' terms and India's DPDP Act. It is designed for data minimisation, consent and easy deletion from day one.

## Planned features

1. **What-if savings simulator:** "Biryani 3×/week → 2×/week = ₹X/year".
2. **Weekly food-budget coach:** email first, WhatsApp later.
3. **Fee & discount X-ray:** total platform, delivery and packing fees; is Swiggy One / Zomato Gold worth it for you?
4. **Dish normalisation:** "Chicken Dum Biryani (Half)" and "Hyderabadi Chicken Biryani" counted as the same dish (rules + sentence embeddings + pgvector).
5. **Hinglish chat over your own spending:** "Maine pichle 6 mahine me biryani pe kitna kharch kiya?"

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.13, FastAPI, managed with `uv` |
| Database & auth | Supabase (Postgres, Auth, row-level security, Storage) |
| PDF parsing | pdfplumber, rule-based |
| Crypto | `cryptography` (AES-256-GCM envelope encryption) |
| App (planned) | React Native + Expo, Android first |

## Quality bar

One gate, `scripts/check`, runs locally before every push and in CI:

- format, lint and **pyright strict** type checks
- **1,400+ tests**, with branch-coverage floors of 95% on the parsers and 90% on the API, DB, crypto and storage packages
- **326 pgTAP database tests** (grants, RLS, functions, storage), a schema-drift check, and a check that merged migrations are never edited
- an accuracy scorecard on real invoices (run locally; real invoices are never committed)
- gitleaks secret scanning

## Getting started

Requirements: [uv](https://docs.astral.sh/uv/) with Python 3.13, Node.js (for the Supabase CLI and git hooks), and Docker Desktop (for local Supabase).

```bash
git clone https://github.com/Aadharbindal/food-spend-app.git
cd food-spend-app

# API dependencies
cd api && uv sync && cd ..

# Git hooks and repo tooling
npm install && npx lefthook install
```

**Parse a folder of your own Zomato invoices** (no database needed):

```bash
cd api
uv run fsa-parse /path/to/invoices
uv run fsa-parse /path/to/invoices --out ../samples/report.csv   # or .json
```

Reports contain real order data, so write them under `samples/`, which is gitignored.

**Run the tests:**

```bash
cd api && uv run pytest -q
```

**Run the API with a local database:**

```bash
npm run db:start                     # local Supabase (Docker)
cp api/.env.example api/.env         # every setting, with local values
cd api && uv run uvicorn app.api.app:create_app --factory --no-access-log
```

**Run the full quality gate** (Docker must be running; takes about 10 minutes):

```bash
bash scripts/check
```

## Project structure

```
api/                  FastAPI service and parsers (Python package, src layout)
  src/app/parsers/    invoice parsers (Zomato), sandbox, validation
  src/app/api/        FastAPI app, auth, consent, upload flow
  src/app/db/         database helpers and ingest
  src/app/crypto/     envelope encryption
  src/app/storage/    encrypted invoice store
  src/app/tools/      fsa-parse CLI, scorecard, label helper
supabase/             migrations (forward-only), pgTAP tests, local config
scripts/check         the single quality gate
docs/                 specs, progress log, threat model, parser layout notes
```

## Roadmap

1. ✅ Foundation + Zomato parser, database, encrypted upload pipeline
2. Swiggy parser, basic dashboard, weekly spend email
3. Dish normalisation engine and email-forwarding ingest
4. Savings simulator, fee X-ray, weekly budget coach, "Food Wrapped"
5. Quick-commerce parsers (Zepto, Blinkit, Instamart)
6. Hinglish chat
7. Launch on the Play Store

Detailed progress is in [`docs/PROGRESS.md`](docs/PROGRESS.md) and the security design in [`docs/security/threat-model.md`](docs/security/threat-model.md).
