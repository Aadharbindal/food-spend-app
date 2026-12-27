# M4: Staging and Distribution — Design

Status: approved by the owner (27 Dec 2026).
Its hosting, email and distribution parts are being replaced by
`2026-12-27-m4-zero-cost-hosting-design.md`: the owner decided the same day to spend nothing.

Sources this design argues from:
- `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` §7.2 (milestones), §7.6,
  §7.7 and §7.12 (environments).
- `docs/M2-backlog.md`: the M4 rows and deploy checks.
- `docs/security/threat-model.md` section 3 (residual risks handed to M4),
  `docs/security/breach-runbook.md` section 5, `docs/ops/jobs-runbook.md`.

## 1. Intent

Spendish works, but only while the owner's laptop runs its server. After M4, 5 to 10 real people
install it from a Play Store testing link and use it on their own phones with their own invoices,
with the laptop switched off.

These are real people's food orders. M4 therefore also closes the security and privacy items
that earlier milestones deferred to "the first hosted deploy".

## 2. Goals

1. The API, database, file storage and sign-in email run in the cloud, in Mumbai where the
   provider offers it.
2. A tester installs from Play internal testing, signs in with an emailed code, consents, adds a
   real invoice and sees the order.
3. The maintenance jobs run on schedule, and a failure sends the owner an email.
4. A nightly encrypted backup exists, and restoring it has been rehearsed once, including
   deleting again the accounts that were deleted after the backup.
5. Running cost for up to 10 testers stays at about $0 to $1 a month, apart from the domain.

## 3. Non-goals

- Public launch, the 12-tester closed test, payments and iOS (SP7).
- Swiggy, the weekly spend email and other features (SP2 onwards).
- Analytics (`POST /v1/events`). It needs a new consent and a new notice; with 10 testers the
  owner can ask them. Deferred to SP7. *(call: foundation 7.9 had it in M4)*
- The 3-year inactivity warning and deletion. No account can reach 3 years before December 2029.
  Deferred to SP7; the notice must not claim it is already automatic. *(call)*
- A third-party crash SDK. Play Console reports crashes without one.
- A separate production environment. Staging is the only hosted environment until SP7.

## 4. Anti-goals

- A tester's data lost, or readable by another person.
- A bill nobody expected.
- A secret in the repository, a workflow log or the app. The repository is public.
- A step that works only from the owner's laptop, except creating accounts and entering secrets.

## 5. Approaches

| | A. Free start (chosen) | B. Paid from day one | C. Always-on host outside India |
|---|---|---|---|
| Database | Supabase Free, Mumbai | Supabase Pro, $25 a month | Supabase Free |
| API | Cloud Run, Mumbai, scales to zero | Cloud Run, one warm instance | Render or Fly, Singapore |
| Monthly | about $0 to $1 | about $35 to $40 | about $2 to $7 |
| Trade-off | No provider backups; the first call after a quiet time is slow | Pays for capacity 10 testers do not need | Order data is processed outside India |

**The owner chose A on 27 Dec 2026.** Moving to B later is a plan change on Supabase and one Cloud
Run setting; neither changes the app.

Prices read on the providers' pages on 27 Dec 2026: Supabase Free has 500 MB of database, 1 GB of
files, no backups, and pauses after a week without activity. Cloud Run's monthly free tier is
180,000 vCPU-seconds for services and 240,000 for jobs. Cloud Scheduler gives 3 free jobs, then
$0.10 each a month. Secret Manager gives 6 free secret versions, then $0.06 each. Resend Free sends
100 emails a day and only from a domain we own. A Play Console account costs $25 once.

## 6. Design

### 6.1 Overview

```
 Phone (Play internal testing)
   | https                         | https
   v                               v
 Supabase, Mumbai                Cloud Run service "api", Mumbai
   Auth, Postgres + RLS,   <----   FastAPI, scales 0 to 2
   private file storage            |
   |                               v
   | sign-in code                Google Cloud Storage, Mumbai
   v                               deletion ledger, encrypted backups
 Resend -> tester's inbox          ^
                                   |
 Cloud Scheduler -> Cloud Run jobs (hourly, daily, weekly, backup)
```

The app reads orders straight from Supabase, so a sleeping API does not slow Home, Orders or
Insights. It affects consent, uploads, corrections, export and deletes.

### 6.2 The API on Cloud Run

- One container image (`api/Dockerfile`): Python 3.13 slim, dependencies from `uv.lock`, a
  non-root user, base image pinned by digest. The API and the jobs run the same image.
- Service: 1 vCPU, 1 GiB, second-generation environment, 0 to 2 instances, request-based billing.
  The maximum of 2 also caps the bill in a flood.
- `MAX_CONCURRENT_PARSES=1` and `MAX_WAITING_PARSES=3`. One parse may use 512 MB, so two at once
  would not fit in 1 GiB. The longest wait stays at 4 rounds of 15 s, under the 120 s stale limit.
- The database is reached through Supabase's session pooler, because the direct address is IPv6
  only on the free plan. TLS verifies the server's certificate. The pools of both instances and
  the jobs together must stay under the plan's connection limit; the plan sets the numbers.
- `EXPOSE_API_DOCS` stays unset.
- The app calls the service's `run.app` address. Moving to our own domain is SP7, and the old
  address keeps working then.

### 6.3 Security work before the first deploy

| Item | Decision |
|---|---|
| PDF worker isolation | On Linux the worker installs a seccomp filter, before it reads the PDF, that refuses new sockets and new programs. The API process marks itself non-dumpable, so the worker cannot read its secrets through `/proc`. If the filter cannot be installed, the parse fails; it never runs unprotected. Tests in Linux CI prove a socket, a new program and reading the parent's environment all fail |
| Bad-token flood | An in-memory limit per client address: after 20 refused tokens in a minute the API answers 429 without a database write. The address is the one Google's front end appends, never one the client sent. Addresses are not logged or stored by the app |
| Limits at the network edge | Deferred to SP7, as they need a paid load balancer. Until then the instance cap, the per-user limits and the limit above apply. Stays in the threat model as a residual risk |
| Secrets | Google Secret Manager, one secret per value; each service account reads only its own |
| `https` only | A release build of the app refuses an `http` address, except the measuring build and CI's compile check |
| Password sign-in | The hosted project allows only the emailed code and, once set up, Google |

### 6.4 Deletion ledger and backups

**Ledger.** A Google Cloud Storage bucket in Mumbai, outside Supabase, so a database restore cannot
rewind it. `DeletionLedger` keeps its four operations and gets a second backend: put-if-absent
becomes a write conditioned on the object not existing. It uses the existing HTTP client and the
service account's own identity, with no key file. A setting picks the backend; local development
keeps the Supabase bucket, and a hosted API or job refuses to start without the Google one.

**Backup.** Supabase Free has none, so a nightly job makes ours:
- It dumps the `public` and `auth` schemas, encrypts the dump with a key of its own, and writes it
  to a second bucket. The bucket deletes objects after 7 days, so `BACKUP_WINDOW_DAYS=7`.
- It uses its own database login and service account. That account can add backups, but can
  neither read nor delete them.
- Invoice PDFs are not in it. They live at most 30 days in normal use, and the order data is in the
  database. If the whole project were lost, the held PDFs would be lost too. The notice says so.

**Rehearsal.** With three test accounts: delete the first, back up, delete the second, restore the
backup into an empty local stack, and run `replay-deletions`. The second account comes back with
the restore and must be deleted again; the first must stay gone; the third must still open its
order. The steps go into the breach runbook.

**Keys.** Without the master keys, stored PDFs, snapshots and backups cannot be opened. The owner
keeps one copy of the key set in a password manager, off the laptop.

### 6.5 Scheduled jobs

A new command, `fsa-jobs scheduled hourly|daily|weekly`, runs the commands the runbook lists for
that cadence one after another. It continues after a failure and exits with the worst code. That
gives three schedules, and the backup is the fourth. Each runs as a Cloud Run job with the
`fsa_jobs` login; the backup uses its own.

An email goes to the owner when a job fails, when a daily or backup run is missing for 26 hours, or
when the API answers with repeated 5xx errors. The hourly job should also keep the free database
from pausing; this is checked in the first two weeks.

### 6.6 Database and sign-in

- One Supabase project in Mumbai. Migrations go through `supabase db push`, never the seed. Login
  roles are made by a script with generated passwords that are never printed.
- After the first push, the grant, row-security and bucket tests (pgTAP 001 to 004) run against the
  hosted project. Reading the push output is not enough.
- Sign-in emails go through Resend from our domain, with the project's 6-digit code template, valid
  for 1 hour. The hourly email limit is set for a day when all testers join.
- Google sign-in is switched on once its client IDs exist. Code sign-in does not wait for it.
- Every deploy check in `docs/M2-backlog.md` (list-v2, duplicate put, clock, `max_rows`, templates)
  is run and its result recorded.

### 6.7 Deploying

- `infra/` holds one repeatable script that creates the Google resources, so the setup is
  reviewable and can be rebuilt. No Terraform for one environment. *(call)*
- `deploy-staging.yml` is started by hand from `main` and waits for the owner's approval in GitHub.
  It pushes migrations, builds the image, deploys the API and jobs, then calls the health check.
  A failed check sends traffic back to the previous version.
- GitHub signs in to Google with short-lived identity tokens; no Google key is stored in GitHub.
- Migrations only go forward, so each one must work with the API version before it.

### 6.8 The app release

- `android-release.yml`, started by hand, builds a signed app bundle with the hosted addresses. The
  version code comes from the run number. The owner uploads it to Play Console.
- Google holds the app signing key (Play App Signing). We hold an upload key: one copy in GitHub's
  protected environment, one in the owner's password manager.
- The package ID is fixed for ever by the first upload, so the domain comes first.
  Proposal: `app.spendish` if we own `spendish.app`; otherwise the reverse of the domain we buy.
- Settings gains an "Open-source licences" screen, generated from the shipped packages and fonts.
- A small static site on our domain carries the privacy notice and how to delete an account. Play
  asks for both links.
- Four Maestro flows (sign in, upload, correct, delete account) run in GitHub Actions on an emulator
  against a local stack. They run on demand and before a release, not on every push. The laptop never
  runs the emulator.

### 6.9 Privacy documents

The notice becomes final text: the owner's name and contact, processors (Supabase; Google Cloud;
Resend), the 7-day backup window, that Google's request logs hold IP addresses for 30 days, and
that the email address goes to Resend, which may process it outside India. The version, both hashes
and the app's copy change together. A person with legal knowledge should read it before public
launch; for invited testers the owner decides.

## 7. What the owner does

Each step comes with instructions when it is needed. Passwords, card details and keys are typed by
the owner, never sent in chat.

1. Choose and buy a domain.
2. Create accounts: Google Cloud (a card is required), Supabase, Resend, Play Console ($25; identity
   checks can take days, so start early).
3. Approve the notice text and give a grievance email address.
4. Save the key set and the upload key in a password manager.
5. Give 5 to 10 testers' Google account addresses to Play Console directly, never to the repository.

A budget alert at $5 emails the owner. An alert does not stop spending; the instance cap limits it.

## 8. Order of work

| Slice | Contents | Needs from the owner |
|---|---|---|
| **M4a** Ready to host | Dockerfile, worker isolation, token limit, ledger backend, backup and `scheduled` commands, `https` rule, licences screen | Nothing |
| **M4b** Hosted | Accounts, `infra/`, deploy workflow, database, email, schedules, alerts, deploy checks, restore rehearsal | Domain, accounts, notice |
| **M4c** To testers | Signed build, site, Maestro flows, Play internal testing, full check on the owner's phone | Play Console, testers |

Each slice is its own branch and pull request, with the full gate and a security review before the
merge.

## 9. Done when

1. With the laptop off, a phone installs from the Play link and completes sign-in, consent, upload,
   correction, export and account deletion.
2. A second account cannot read the first one's rows or files on the hosted project.
3. Every scheduled job has run on its own at least once, and a job made to fail sent an email.
4. The restore rehearsal passed and its steps are written down.
5. Every M4 row in the backlog and threat model is closed, or moved to SP7 with its reason.
6. The first month's Google bill is under $1.

## 10. Risks

| Risk | Answer |
|---|---|
| Seccomp or `/proc` protection behaves differently on Cloud Run | Tried on Cloud Run at the start of M4b, before any real data |
| Custom login roles or advisory locks misbehave through the pooler | First check after the database exists; the fallback is Supabase's IPv4 add-on, a paid option the owner would decide on |
| The first call after a quiet time is slow | Measured on the phone. If a tester would notice, one warm instance is about $13 a month, the owner's decision |
| Free limits reached | Supabase and Google usage looked at weekly while testers are active |
| Play identity checks take days | The owner starts them during M4a |

## 11. Left to the builder

Exact versions, pool sizes, schedule times, script layout, the encryption format of the backup
(reusing `app.crypto` where it fits) and the static site's host, within the limits above.
