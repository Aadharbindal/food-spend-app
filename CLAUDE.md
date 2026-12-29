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
- Full quality gate (format, lint, types, OpenAPI freshness, database reset + pgTAP + drift + migration immutability, tests + per-package coverage floors, scorecard, the app section (`npm ci`, `tsc`, ESLint, Prettier, generated-types freshness, Jest + coverage floor), gitleaks): `bash scripts/check` (needs Docker Desktop running; took 31 to 46 minutes on this laptop on 2026-12-26). If the local stack is down it starts only the services the tests use (`scripts/start-supabase`, shared with CI)
- Parse invoices: `cd api && uv run fsa-parse <folder>`
- Parse invoices to a report: `cd api && uv run fsa-parse <folder> --out ../samples/report.csv` (or `.json`). Reports hold real order data: write them under `samples/` (gitignored); `report.csv`/`report.json` and `*.report.csv`/`*.report.json` are gitignored anywhere as a backstop
- Accuracy scorecard on real samples: `cd api && uv run python -m app.tools.scorecard [--gate]` (`--gate` fails on any miss)
- Golden-file helper: `cd api && uv run python -m app.tools.label_helper`
- `api/tests/real` reads the gitignored `samples/` folder and runs locally only (skips when it is absent)
- Tests only: `cd api && uv run pytest -q`
- Run the API locally (needs `api/.env`, see `.env.example`): `cd api && uv run uvicorn app.api.app:create_app --factory --no-access-log` (the app writes its own redacted request log; `/docs`, `/redoc` and `/openapi.json` are served only with `EXPOSE_API_DOCS=true`, local only)
- Fill a local account with synthetic orders (needs the local stack, the local API and a user who has signed in and consented in the app; refuses anything but localhost): `cd api && uv run python tests/dev/seed_dev_orders.py --email <user> --count 40` (at most 100 a run; `--first 100` adds other orders)
- Maintenance jobs: `cd api && uv run fsa-jobs <command>` (`uv run fsa-jobs --help` lists them). `scheduled hourly|daily|weekly` runs every job of that cadence, one after the other. They read `api/.env.jobs` (gitignored; copy `api/.env.jobs.example`): the API's settings with the jobs' own `DATABASE_URL`, a login in `fsa_jobs` (locally `fsa_jobs_local`), never the API's; `--env-file` names another file. Common options `--dry-run` and `--batch-size N` (default 500); `reparse --order <id>`, `inactivity-report --ids`, `resolve-feedback <feedback_id>`, `clear-merchant-name <merchant_id>`. One JSON summary line on stdout; exit 0 / 1 (an item failed) / 2 (configuration or usage). Cadence and failure handling: `docs/ops/jobs-runbook.md`
- Encrypted database backup (hosted, nightly): `cd api && uv run fsa-backup run`; open one: `uv run fsa-backup open <sealed file> --out <file>`. Its own settings and login (`api/.env.backup`, copy `api/.env.backup.example`), never the API's; needs `pg_dump` 17. Restore: `docs/security/breach-runbook.md`, section 5
- The hosted image: `docker build -t spendish-api api`; `bash scripts/check-image` builds it and checks how it runs (CI's `image` job; not part of `scripts/check`)
- Regenerate `api/openapi.json` after any endpoint change (the gate fails when it is stale): `cd api && uv run fsa-api-openapi`
- Local Supabase (Docker Desktop must be running; CLI pinned in `package.json`): `npm run db:start` / `db:stop` / `db:reset` (re-applies migrations + `supabase/seed.sql`) / `db:test` (pgTAP tests in `supabase/tests`)
- `supabase/seed.sql` is local-only (it creates a login role with a published password): never run `supabase db push --include-seed` or the seed against a hosted project
- App (Expo, run from `app/`; Node 22): install `npm ci`; checks `npx tsc --noEmit`, `npx eslint . --max-warnings 0`, `npx prettier --check .`; tests `npx jest` (`npx jest --coverage --ci` as the gate runs it). Settings: copy `app/.env.example` to `app/.env` (public `EXPO_PUBLIC_*` values only; the emulator reaches the host at `10.0.2.2`)
- App on the Android emulator (development build): `cd app && npx expo run:android`. `ANDROID_HOME` must point at the SDK (on this machine `%LOCALAPPDATA%/Android/Sdk`; set it in the shell, not system-wide). Release compile check as CI runs it: `npx expo prebuild --platform android --no-install && cd android && ./gradlew assembleRelease -x lint` (`android/` is generated and gitignored; never edit it)
- App privacy notice: `cd app && bash scripts/sync-notice.sh` after `docs/legal/privacy-notice.md` or its version changes (a test fails when it is stale)
- App licence list: `cd app && node scripts/gen-licences.mjs` after `app/package-lock.json` changes (a test fails when it is stale)
- App generated types: `cd app && bash scripts/gen-types.sh` after a migration or an endpoint change (needs the local stack; regenerate `api/openapi.json` first); `bash scripts/check-types-fresh.sh` is the gate's staleness check

## Structure
- `api/` Python package (src layout): `src/app/parsers/` invoice parsers (`zomato/` holds the Zomato COMBINED parser; `limits.py` the PDF size cap and parse timeout shared with the API and storage; `isolation.py` what the PDF worker gives up on Linux before it reads a file: sockets, new programs, reading other processes), `src/app/tools/` CLI, scorecard and label helper, `src/app/config/` runtime configuration with no HTTP dependency (`Settings`, key maps, app versions, the HTTP client settings for Supabase services, `logging` the redacting JSON logger, `clock` the injectable clock), `src/app/identity/` who a request or job acts for (`Caller`, the subject hash, the Auth admin client), `src/app/api/` FastAPI service (`create_app`, app state and `pool_of` in `state.py`, error model, request logging, `/v1` routers (consent, invoices, me, orders, feedback), JWT auth and the recent-sign-in check `auth.py`, the limit on refused tokens per address `auth_failures.py`, consent, the upload flow `upload.py` and its admission gate, the invoice-delete flow `invoice_deletion.py`, held-PDF opening `held_pdf.py`), `src/app/db/` database helpers (pool and read-committed transactions, the profile lock, rate limit, security events, merchants, ingest, `order_children` (the children and totals every writer shares), `conflicts`, `rebuild` (next source after a source invoice is deleted; reused by `reparse`), `reparse` (the re-parse apply step), `invoice_fields` (the parse fields ingest and `reparse` write), `claims` (`STALE_CLAIM`, shared by the upload re-claim and `reset-stuck`), `retention` (the purges' SQL), `subject_hashes` (the account's consent hash history and windows), `corrections`, `orders`, `item_deletion` (order and invoice deletes), `feedback`, `pdfs`, `export` (catalog-driven, `EXPORT_REGISTRY`), `deletion` (`DELETE /v1/me` steps), `consent_audit`, `errors`), `src/app/crypto/` envelope encryption (per-user DEKs wrapped by a master key), `src/app/storage/` Supabase Storage (`bucket.BucketClient` the shared HTTP client, `store` the encrypted invoice store with prefix delete and `list_all`, `ledger` the deletion ledger (hosted: the vault, a second Supabase project; local: a Supabase bucket), `vault` signing in to the vault, `backups` the sealed backups there, `held` reading a held PDF), `src/app/jobs/` the `fsa-jobs` CLI (`runner` the run rules, `cli`, one module per job: `reset_stuck`, `purges`, `purge_pdfs`, `sweep_orphans`, `deletions` (finish, replay, purge-ledger), `reparse`, `rewrap_keys`, `owner` the owner tools, `purge_backups`, `backup` the separate `fsa-backup` program and `server` the hosted `fsa-jobs-server` that Supabase's timer calls; never imports `app.api`), `Dockerfile` and `.dockerignore` the hosted image, `openapi.json` (generated), `tests/` (`tests/real` is local-only, `tests/repo` pins repo tooling, the services CI starts, the test harness, the DB enums, the layering and the privacy-notice hash (no `app.api` or `fastapi` import below the API), `tests/api` the API, `tests/db` the `app.db` helpers, `tests/jobs` the jobs (`support.py` helpers, `commands.py` the `CommandCase` list every command runs through), `tests/config`, `tests/identity`, `tests/crypto` and `tests/storage` their packages; `tests/db_harness.py` + `tests/conftest.py` give `db`-marked tests the local stack, test users and an `api_client`; `tests/upload_support.py` the upload helpers; `tests/order_support.py` orders made the way ingest makes them; `tests/api/account_support.py` an account with rows in every registry table, for the data-rights tests; `tests/fake_clock.py` the frozen clock), `.env.example` (every API setting, local values), `.env.jobs.example` (the jobs' env file), `.env.backup.example` (the backup's)
- `app/` the Expo Android app, its own npm project (versions pinned exactly in `app/package.json`): `app.config.ts` (package `app.spendish.dev`, or `app.spendish` for the testers' release, scheme `spendish`, `allowBackup: false`, `singleTask` main activity, fingerprint runtime version, Geist embedded by the `expo-font` plugin; it cannot import TypeScript modules, so `app.config.test.ts` pins its copied token values), `src/app/` expo-router routes (`_layout.tsx` opens and closes route groups by the auth gate's phase: `(onboarding)`, `(main)` (its `(tabs)` are Home, Orders, Insights, Account), `review-consent`, `update-required`, `notice`; `+native-intent.tsx` takes a share instead of a link), `src/features/` one folder per feature (`auth/`: `AuthGate` the one place that decides which screens may show, session, sign up and log in (email code, password, Google), the reset, `testing/` the fakes the route tests share; `consent/`: the pending consent, sending it, the notice screens; `orders/` Home, Orders, Dish and Order: queries, the month's plate and budget, the tip, the sample orders (`sampleOrders`), the month picker, corrections, reports, deletes; `insights/` what ordering less saves, fees, weekdays; `account/` the name kept on the phone (`useProfile`), the name step, Account (its card, the picture of a month, the spreadsheet, the settings of this phone); `lock/` the app lock over all of it; `tabs/` `TabScreen`, which draws the menu on every tab; `errors/` what shows when a screen fails to render; `launch/` the film the app opens with, which takes over from the splash screen; `upload/` the Upload and Upload done screens, the picker and the share listener; `settings/` Settings, export, account delete, the guide), `src/ui/` the design system (`tokens.ts` the one source of colour, type, spacing, radius and motion; `motion/useMotionPolicy` reduced motion + low-RAM switch, `motion/useVisualClock` the clock every live visual runs on: it stops unfocused, in the background and off screen; `visuals/` the realistic visuals: `useFramePlayer` plays the packed 3D frames, `shaders` the SkSL, `BudgetPlate` the month on Home, `SteelCard` the card on Account, `posterDrawing` the picture of a month, `PlateGlow` (with `daylight`) the light behind it and `SlipCurtain` (with `curtainMotion`) the slip over it, `SpendPlates` its chart, `LaidTable` an empty Home, `paper*` the 3D invoices, `DishOrbit` and `Envelope` the pictures of signing in; `SplitBar` what a sum is made of, in one flat bar; `StageScreen` a picture over words and `BackHeader` the way back above it; `primitives/CountUp` numbers that count up; `DensityCanvas` the only Skia canvas, right also after the display size changes), `src/lib/` (`format` money/date/percent, `config` the zod-validated `EXPO_PUBLIC_*` settings, `api` the API client, `appGate` what the API blocks (403 `consent_required` waits for the consent and is sent again once, 426 update), `session` and `sessionStore` the encrypted session and sign-out, `uploadQueue` (with `queueItems`, `queueFiles`, `queueOwner`) the upload queue that survives restarts and knows whose files it holds, `shareIntake` the only user of `expo-sharing`'s receiving half (`shareNews` counts what a share brought), `connection` the only user of NetInfo, `serverWake` wakes the free server when the app opens, `pdfCache` and `cacheFolder` files that must not stay on the phone, `dishes` which photo a dish name gets, `summary` the numbers of a period, `dishStats` one dish, `habits` how often and what less saves, `insights` the numbers of the Insights page, `cities` and `discounts` what went to each city and what discounts took off, `amountRange` an amount somebody can set, `slips` what the slip on Home says, `orderSearch` the Orders page, `phoneStore` one value kept encrypted on the phone for one account, on it `profileName` the name, `budget` the monthly budget and `phoneSettings` the app lock, hidden amounts and reminder (none is ever sent to us), `deviceLock` the only user of `expo-local-authentication`, `reminder` the weekly notification, `amountsHidden` whether `format` masks amounts, `sharedFile` a file made for the share menu, `sampleMode` whether the sample orders are shown, `notice` the bundled privacy notice, generated), `src/types/` generated only (`database.ts`, `api.ts`), `scripts/` (`gen-types.sh`, `check-types-fresh.sh`, `sync-notice.sh`), `assets/fonts/` Geist 400-800 (OFL), `assets/visuals/` packed 3D frames (made by `docs/design/m3/render3d/pack_frames.py`; `metro.config.js` bundles `.frames`) and the menu's 3D icons and Home's plates (`pack_icons.py`; the icons always upright), `jest.config.js` (coverage floor), `eslint.config.js` (bans `any`, `console` in `src/` and colour literals outside the tokens), `.env.example`
- `supabase/` local Supabase project: `config.jsonc`, `migrations/` (forward-only, never edited once merged), `tests/` (pgTAP `001`-`017`: grants, RLS, functions, storage, user keys, merchant names, feedback pins and the held-PDF functions, order corrections (`orders.corrected_at`), `009` the jobs role and `security_events.details`, `010` the security-events purge, `011` the consent-audit purge, `012` the deletion-ledger bucket, `013` account subject hashes, `014` `parse_feedback.resolved_at`, `015` the backup role, `016` the limit of accounts, `017` `orders.merchant_city`), `seed.sql` (local only; creates `fsa_api_local`, `fsa_jobs_local` and `fsa_backup_local`), `hosted/` SQL run by hand on the hosted projects, never migrations (`vault.sql` the vault's rules, `schedules.sql` the timers), `templates/sign-in-code.html` (the sign-in email with the 6-digit code; the hosted project needs it too)
- `scripts/check` the single quality gate used by the pre-push hook and CI (includes the db and app sections); `scripts/check-image` the hosted image's checks; `scripts/deploy-staging` deploys an image and goes back when it does not come up; `scripts/sign-apk` signs the testers' APK and checks it, `scripts/seal-apk` seals it for the public artifact and opens it; `scripts/build-site` puts the public page together and refuses a draft notice; `scripts/run-e2e` runs the end-to-end flows on a connected device; `scripts/start-supabase` the services the gate needs, `scripts/keep-ports-free` keeps their ports free on GitHub's runners, `scripts/reset-db` its database reset; `scripts/check-migrations-immutable` fails if a migration already on `main` changes
- `e2e/` the end-to-end flows in Maestro (sign in, upload, correct, delete the account), `site/` the public page in Jekyll (the notice, how to delete an account)
- `lefthook.yml`, `commitlint.config.cjs` git hooks and Conventional Commit linting
- `.github/` CI workflow (the gate, the Android release build `android-build`, the hosted image `image`, gitleaks), `android-debug-apk.yml` (the arm64 debug APK for the owner's phone), `android-measure-apk.yml` (a release build to measure on it, from a push to `measure/**`), `deploy-staging.yml` (by hand from `main`, held for the owner's approval), `android-release.yml` (the testers' APK, signed in a job of its own that the owner approves), `pages.yml` (the public page, by hand), `e2e.yml` (the flows on an emulator: weekly, by hand, and when they change), `actions/release-apk` (the one place that builds a release APK in those) and Dependabot (npm in `/` and `/app`, uv, actions, docker)
- `docs/` research report, specs, plans, `PROGRESS.md` (progress log), `M2-backlog.md` (open items and hand-offs for M4 and later), `security/threat-model.md` (assets, actors, controls with their tests, residual risks), `security/breach-runbook.md`, `ops/jobs-runbook.md`, `ops/deploy-runbook.md` (setting up the hosted projects, releasing, going back), `ops/release-runbook.md` (the signing key, a release, a new tester), `ops/measure-release-build.md`, `legal/privacy-notice.md` (`v2`; its SHA-256 is in `api/.env.example`, pinned by `tests/repo/test_privacy_notice.py`: bump both together) and `legal/processors.md`, `parsers/zomato-layout.md`
- `samples/invoices/` real invoices; gitignored, never commit or copy into tests

## Rules
- Commits: Conventional Commits, signed (SSH), no AI attribution lines.
- Python 3.13 pinned in `api/.python-version`; money is integer paise (never float); customer personal data never enters parsed output, snapshots or logs.
- Coverage floors (`scripts/check-coverage-floors`, run by `scripts/check`): `app.parsers` 95%; `app.api`, `app.db`, `app.crypto`, `app.storage`, `app.config`, `app.identity`, `app.jobs` 90% (branch, and statements + branches). The Expo app: 85% statements and branches for `app/src/lib` and `app/src/features` (`app/jest.config.js`; a directory joins once it holds source).
- App: TypeScript strict with `noUncheckedIndexedAccess`; every colour, size, radius and motion value comes from `app/src/ui/tokens.ts`; every animation reads `useMotionPolicy()`; money stays integer paise until `formatMoney`.

## Data we store (minimise!)
Order date, platform, restaurant/store, item name (raw + normalised), quantity, unit price,
discounts, fees (delivery/platform/packing/handling), taxes, total, and the city the restaurant is in
(the end of the restaurant's address; the rest of it is dropped). NO user address, NO phone number.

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
M1 and M2 (M2a, M2b, M2c-1, M2c-2) are done: Zomato COMBINED invoice parser (`zomato-invoice-2.6.0`), sandbox, scorecard gate, `fsa-parse` CLI, snapshot format v1, the database foundation (RLS, triggers, private bucket), the upload pipeline (FastAPI app, JWT auth, consent, rate limits, envelope encryption, encrypted Storage, atomic idempotent `POST /v1/invoices`), and data rights (M2c-1: catalog-driven `GET /v1/me/export`, crash-safe `DELETE /v1/me` with a recent-sign-in check, `GET /v1/invoices/{id}/pdf`, `PATCH /v1/orders/{id}` corrections, `DELETE /v1/orders/{id}`, `DELETE /v1/invoices/{id}` with source rebuild, `POST /v1/feedback` with PDF pins; `app.config`/`app.identity` layering). M2c-2: the `fsa-jobs` CLI on its own `fsa_jobs` role (reset-stuck, sweep-orphans, purge-pdfs, purge-failed, purge-security-events, purge-consent-audit, finish-deletions, replay-deletions with the deletion ledger bucket, purge-deletion-ledger, reparse, rewrap-keys, and the owner tools resolve-feedback, clear-merchant-name, inactivity-report), `security_events` append-only for the API with a `details` column, email-change re-consent with per-hash windows, the privacy notice (now `v2`), processors list, breach runbook and jobs runbook. Threat model in `docs/security/threat-model.md`. M3, the Expo Android app (sign-in with an email code, consent, Home, Order with corrections and reports, upload queue and share sheet, Settings with export and account delete, the guide, offline reading while the app is open), is merged. The fuller app (menu, Orders with search, Dish, Insights, Account, the name step; spec `docs/superpowers/specs/2026-12-26-app-tabs-design.md`) is merged too. M4 (staging and distribution, spec `docs/superpowers/specs/2026-12-27-m4-staging-distribution-design.md`, its hosting replaced by `docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md`: nothing may cost money, no card anywhere) is merged and live since 2026-12-28: two free Supabase projects (the service and the vault), the API and the job server on Render's free plan, timers in `pg_cron`, alerts from Healthchecks.io, the public page on GitHub Pages, and the signed APK `app.spendish` on the owner's phone and in a shared Drive folder for the testers. Deploys and releases are workflows started by hand that wait for the owner's approval (`docs/ops/deploy-runbook.md`, `docs/ops/release-runbook.md`). Version 0.2 (sign up and log in apart, passwords, open sign-up for 100 accounts, the budget plate and sample orders on Home, spending by city, discounts, orders over an amount of one's own, a fuller Account with app lock; spec `docs/superpowers/specs/2026-12-28-accounts-and-home-design.md`) is live since 2026-12-29. What is still to be seen on the live service is in `docs/PROGRESS.md`. The phone checks still open are in `docs/PROGRESS.md`. Open items, deploy checks and owner placeholders are in `docs/M2-backlog.md`.
