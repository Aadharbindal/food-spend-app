# CLAUDE.md — Food Spending Intelligence App

This file gives Claude Code the full context from the planning/research chat (claude.ai, Nov–Dec 2026).
Read `docs/Spending_Intelligence_Research_Report.pdf` for the complete research (in Hinglish).

## Who I am
- Aadhar Bindal, final-year B.Tech IT student (JECRC University, Jaipur). Solo developer.
- Comfortable with full-stack (Next.js/React, Python/FastAPI), AI/ML, Postgres/pgvector.
- I usually talk in Hinglish; code and code comments stay in English.

## The idea (one line)
A "Personal Spending Intelligence" app for Indian food-delivery and quick-commerce users
(Zomato, Swiggy, Zepto, Blinkit, Instamart) that shows spending at dish/item level AND helps
the user change behaviour (save money), not just another dashboard.

Example question a user should be able to ask:
"Maine pichle 6 mahine me Biryani pe kitna kharch kiya, aur agar har hafte ek order kam karta to kitna bachta?"

## Key research findings (why the product looks like this)
- Competition exists: Snackalytics (~20k users), "Spending Calculator for Swiggy & Zomato" (~100k),
  MunchMetrics, Carthole, DineProfile (5 apps, ₹199). Dish-level dashboards are table stakes now.
- All competitors are unofficial (browser cookies / OTP relay / scraping). Zomato and Swiggy ToS
  forbid automated access. IT Act Sec 43/66 risk. So: NO scraping, NO browser-session API calls,
  NO logging in on the user's behalf.
- Swiggy Builders Club (official, Apr 2026) has MCP tools `get_food_orders`, `get_food_order_details`
  (Instamart: `get_orders`, `get_order_details`). OAuth 2.1 + PKCE, 5-day tokens, review-based
  production access. Terms ban "competitive intelligence or benchmarking". Phase-2 integration.
- Gmail OAuth (`gmail.readonly`) needs restricted-scope verification + yearly CASA audit. Avoid for MVP.
- DPDP Act 2023 / Rules 2025: main obligations live from 13 May 2027. Design for it from day 1:
  clear consent notice, data minimisation, encryption, easy delete/export, breach process.
- Expense trackers have weak retention (~6% D30 for finance apps). Need a recurring reason
  to come back (weekly budget nudge) and value tied to savings.

## Differentiators (what to build beyond a dashboard)
1. What-if savings simulator ("Biryani 3x/week -> 2x/week = ₹X/year").
2. Weekly food-budget coach (email first, WhatsApp later).
3. Fee & discount X-ray (platform/delivery/packing fees total; Swiggy One / Zomato Gold worth-it check).
4. Cross-app price comparison — only from user-uploaded invoices, never from Swiggy API data.
5. Hinglish AI chat over the user's own spending.
6. Dish normalisation engine ("Chicken Dum Biryani (Half)" == "Hyderabadi Chicken Biryani") — the ML moat.

## MVP scope (4–6 weeks)
- Input: PDF invoice upload (Zomato first, then Swiggy) + per-user email-forwarding address.
  Optional: UPI/bank statement CSV/PDF for total-spend reconciliation (merchant-level only).
- Pipeline: parse -> normalise items -> store -> dashboard (dish / restaurant / app / month)
  -> savings simulator -> weekly budget email.
- Out of scope for MVP: browser extension, Gmail OAuth, Account Aggregator.

## Tech stack
Source of truth: `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` (sections 1 and 6).
| Layer | Choice |
|---|---|
| App | React Native + Expo (TypeScript), Android first (replaces the earlier PWA/Next.js plan) |
| Backend | FastAPI (Python 3.13, managed with `uv`) |
| DB / Auth | Supabase (Postgres + Auth + Row-Level Security); the app reads Supabase directly, FastAPI does writes and heavy work |
| PDF parsing | pdfplumber, rule-based; LLM fallback later (sub-project 5) |
| Email ingest | Cloudflare Email Workers or Postmark inbound (sub-project 3) |
| Normalisation | sentence embeddings + pgvector + rules (sub-project 3) |
| Nudges | email first; WhatsApp Business API later |
| Later | Swiggy MCP client (OAuth 2.1 PKCE) |

## Roadmap (7 sub-projects)
1. Foundation + Zomato parser (current; M1 = parser + CLI, then app + Supabase)
2. Swiggy parser + basic dashboard + simple weekly spend email
3. Dish normalisation engine + email-forwarding ingest
4. Savings simulator, fee X-ray, full weekly budget coach, "Food Wrapped"
5. Quick-commerce parsers (Zepto, Blinkit, Instamart) + LLM fallback parsing
6. Hinglish AI chat
7. Launch (Play Store production, payments, iOS, production hardening)

## Commands
Run from the repo root unless noted. uv and Python 3.13 are required (the machine default Python must not be used).
- Install API deps: `cd api && uv sync`
- Install git hooks and repo tooling: `npm install && npx lefthook install`
- Full quality gate (format, lint, types, OpenAPI freshness, database reset + pgTAP + drift + migration immutability, tests + per-package coverage floors, scorecard, gitleaks): `bash scripts/check` (needs Docker Desktop running; takes about 10 minutes)
- Parse invoices: `cd api && uv run fsa-parse <folder>`
- Parse invoices to a report: `cd api && uv run fsa-parse <folder> --out ../samples/report.csv` (or `.json`). Reports hold real order data: write them under `samples/` (gitignored); `report.csv`/`report.json` and `*.report.csv`/`*.report.json` are gitignored anywhere as a backstop
- Accuracy scorecard on real samples: `cd api && uv run python -m app.tools.scorecard [--gate]` (`--gate` fails on any miss)
- Golden-file helper: `cd api && uv run python -m app.tools.label_helper`
- `api/tests/real` reads the gitignored `samples/` folder and runs locally only (skips when it is absent)
- Tests only: `cd api && uv run pytest -q`
- Run the API locally (needs `api/.env`, see `.env.example`): `cd api && uv run uvicorn app.api.app:create_app --factory --no-access-log` (the app writes its own redacted request log; `/docs`, `/redoc` and `/openapi.json` are served only with `EXPOSE_API_DOCS=true`, local only)
- Regenerate `api/openapi.json` after any endpoint change (the gate fails when it is stale): `cd api && uv run fsa-api-openapi`
- Local Supabase (Docker Desktop must be running; CLI pinned in `package.json`): `npm run db:start` / `db:stop` / `db:reset` (re-applies migrations + `supabase/seed.sql`) / `db:test` (pgTAP tests in `supabase/tests`)
- `supabase/seed.sql` is local-only (it creates a login role with a published password): never run `supabase db push --include-seed` or the seed against a hosted project

## Structure
- `api/` Python package (src layout): `src/app/parsers/` invoice parsers (`zomato/` holds the Zomato COMBINED parser; `limits.py` the PDF size cap and parse timeout shared with the API and storage), `src/app/tools/` CLI, scorecard and label helper, `src/app/api/` FastAPI service (`create_app`, settings, error model, request logging, `/v1` routers, JWT auth `auth.py`, consent, the upload flow `upload.py` and its admission gate), `src/app/db/` database helpers (pool and read-committed transactions, the profile lock, rate limit, security events, merchants, ingest), `src/app/crypto/` envelope encryption (per-user DEKs wrapped by a master key), `src/app/storage/` the encrypted invoice store (Supabase Storage), `openapi.json` (generated), `tests/` (`tests/real` is local-only, `tests/repo` pins repo tooling, the services CI starts, the test harness and the DB enums, `tests/api` the API, `tests/db` the `app.db` helpers, `tests/crypto` and `tests/storage` their packages; `tests/db_harness.py` + `tests/conftest.py` give `db`-marked tests the local stack, test users and an `api_client`; `tests/upload_support.py` the upload helpers), `.env.example` (every API setting, local values)
- `supabase/` local Supabase project: `config.jsonc`, `migrations/` (forward-only, never edited once merged), `tests/` (pgTAP `001`-`006`: grants, RLS, functions, storage, user keys, merchant names), `seed.sql` (local only)
- `scripts/check` the single quality gate used by the pre-push hook and CI (includes the db section); `scripts/check-migrations-immutable` fails if a migration already on `main` changes
- `lefthook.yml`, `commitlint.config.cjs` git hooks and Conventional Commit linting
- `.github/` CI workflow and Dependabot
- `docs/` research report, specs, plans, `PROGRESS.md` (progress log), `M2-backlog.md` (open items and hand-offs for M2c and later), `security/threat-model.md` (assets, actors, controls with their tests, residual risks), `parsers/zomato-layout.md`
- `samples/invoices/` real invoices; gitignored, never commit or copy into tests

## Rules
- Commits: Conventional Commits, signed (SSH), no AI attribution lines.
- Python 3.13 pinned in `api/.python-version`; money is integer paise (never float); customer personal data never enters parsed output, snapshots or logs.
- Coverage floors (`scripts/check-coverage-floors`, run by `scripts/check`): `app.parsers` 95%; `app.api`, `app.db`, `app.crypto`, `app.storage` 90% (branch, and statements + branches).

## Data we store (minimise!)
Order date, platform, restaurant/store, item name (raw + normalised), quantity, unit price,
discounts, fees (delivery/platform/packing/handling), taxes, total. NO address, NO phone number.

## Validation plan (runs in parallel with the build)
- 20 heavy users (₹3,000+/month on food apps); concierge "Aha reports" from their invoices
  with written consent; pre-sell ₹49 vs ₹99/month via UPI.
- Success bar: ≥30% want a 2-week follow-up AND ≥5/20 actually pay. Otherwise pivot
  (one-time "Food Wrapped" report or B2B insights for banks/fintechs).

## Coding conventions (my standing preferences)
- Write developer-friendly code: clear names, small functions, comments where intent isn't obvious,
  so any random coder can understand it.
- Zero duplicated code.
- Before any push/PR: run every test and check locally; push only when everything passes.
- All commits must be signed so GitHub shows the "Verified" badge.

## Current status
M1, M2a and M2b are done: Zomato COMBINED invoice parser (`zomato-invoice-2.4.0`), sandbox, scorecard gate, `fsa-parse` CLI, snapshot format v1, the database foundation (RLS, triggers, private bucket), and the upload pipeline (FastAPI app, JWT auth, consent, rate limits, envelope encryption, encrypted Storage, atomic idempotent `POST /v1/invoices`, threat model in `docs/security/threat-model.md`). Next is M2c (data rights and jobs); start with `docs/M2-backlog.md`, which lists the open items and the M2c hand-offs.

## First tasks for Claude Code
1. Repo structure: monorepo with `api/` (FastAPI) now and the Expo app added in a later milestone (done: `api/` bootstrap).
2. Build the Zomato invoice PDF parser with unit tests against sample invoices in `samples/invoices/` (gitignored — real user data).
3. Design the Postgres schema (users, orders, order_items, normalised_items, fees) with RLS policies.
4. Item normalisation v0 (rules + embeddings).
5. Dashboard + savings simulator.
