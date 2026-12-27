# M4 at zero cost: Hosting and Distribution — Design

Status: approved by the owner (27 Dec 2026).

On 27 Dec 2026 the owner decided to spend nothing and to put no payment card anywhere. This
replaces the hosting, email and distribution parts of
`2026-12-27-m4-staging-distribution-design.md` (goals 1, 2, 4 and 5; sections 5 to 10). Its intent,
non-goals and anti-goals stay, and so does everything M4a built unless section 5 changes it.

## 1. Goals

1. With the laptop off, 5 to 10 invited testers install the app on Android, sign in with an emailed
   code, add an invoice and see the order.
2. No provider holds a payment card, so none can send a bill. At a limit, the service stops.
3. The maintenance jobs and a nightly encrypted backup run by themselves, and a failed or missing
   run emails the owner. A restore has been rehearsed once.

Not a goal: a public launch. Render says of its free services "Do not use them for production
applications". Launching needs a new hosting decision (SP7).

## 2. Approaches

| | A. Render, no card (chosen) | B. Google Cloud, card on file | C. The owner's laptop with a tunnel |
|---|---|---|---|
| Cost | ₹0, certain | About ₹0, not guaranteed | ₹0 |
| Trade-off | Sleeps after 15 idle minutes; 0.1 CPU; outside India | Needs a card | Works only while the laptop is on |

The owner ruled out B. C fails goal 1. Hugging Face needs a paid plan for a Docker app; Koyeb and
Northflank need a card.

## 3. Facts this rests on

Read on the providers' own pages on 27 Dec 2026:

| Service | Free allowance | At the limit |
|---|---|---|
| Render web service | 512 MB, 0.1 CPU, 750 hours a month for all services together, 5 GB traffic; wakes in about a minute; no cron jobs; blocks SMTP | Suspended until next month |
| Supabase | 2 active projects; each 500 MB database, 1 GB files; paused after about 7 quiet days, restorable for a year; no backups | Restricted after a notice |
| Gmail | 500 emails a day; needs 2-step verification and an app password | Sending stops for up to 24 hours |
| Healthchecks.io | 20 checks; reports a failed and a missing ping | — |
| GitHub | Actions, Pages and the container registry for a public repository | — |

Measured on the laptop, 27 Dec 2026, in a container with 512 MB and 0.1 CPU: ready after 31 s; the
largest synthetic invoice took 13.2 s (1.1 s with a full CPU). Highest memory in the two runs: 187 MB.

**Seen in the trial (2026-12-27):**

- A free Render service may be in Singapore, needs no card and reaches Supabase's session pooler.
- The PDF worker's protection works there: all 21 isolation tests pass. The largest made-up invoice
  takes 4 to 5 s with a tenth of a CPU, well inside the 45 s limit.
- The real client is in `CF-Connecting-IP`. A request that brings that header itself is refused with
  403. The last entry of `X-Forwarded-For` is one of Render's own proxies, and it changes.
- `pg_cron`, `pg_net` and Vault work on Supabase's free plan, and `vault.sql` runs in its SQL editor.
- A sleeping service does not always hold the first request: Render answered 502 at once, and still did
  almost two minutes later. Another time it held the request and answered after 14 s. The app asks until the server is up, and an upload is tried for about four
  minutes. The jobs' second call, five minutes later, covers the timers.

**Not known yet:** whether a free Gmail account works as Supabase's mail server.

## 4. Overview

```
 Phone (APK installed by hand)
   |                               |
   v                               v
 Supabase "main", Mumbai         Render "api", Singapore      sleeps when idle
   Auth, Postgres + RLS,  <----    FastAPI
   private invoice files  <----  Render "jobs", Singapore     sleeps when idle
   pg_cron ---- wakes ------------->  fsa-jobs, fsa-backup ----> Healthchecks.io -> owner's email
   | sign-in code                  |
   v                               v
 Gmail -> tester's inbox         Supabase "vault", Mumbai: deletion ledger, encrypted backups
```

Home, Orders and Insights read Supabase directly, so a sleeping API does not slow them.

## 5. Design

### 5.1 The API

- The image from M4a, published to GitHub's registry and pinned by digest. It holds no secret.
- `MAX_CONCURRENT_PARSES=1`, `MAX_WAITING_PARSES=1`, and a hosted parse timeout of 45 s: about three
  times the slowest measured run. The longest wait is then 90 s, under the 120 s stale limit. The
  timeout becomes a setting; 15 s stays the default elsewhere.
- **Waking.** The app calls `/v1/health` when it opens and when Upload opens, and while it waits it
  says that the server is starting. Requests wait long enough for a wake-up. Where the host answers
  502 instead, the app asks again for four minutes, and so does the upload queue.
- **Refused-token limit.** The client's address is read the way Render is seen to send it. If it
  cannot be read reliably, one limit for all addresses replaces it; valid tokens are never limited.
- Supabase replaces its `service_role` key in early 2027. The hosted project starts with the new
  secret key; the code is tested with it.

### 5.2 Jobs

Render has no free cron jobs, and GitHub's terms allow Actions only to "develop and test", so
neither can run them. A second Render service, `jobs`, does. It is separate from the API so that a
break-in there does not reach the jobs' and the backup's logins.

- It has one route that starts work: `POST /run/{hourly|daily|weekly|backup}` with a signed header.
  It answers at once, then runs the existing command as its own process, one at a time.
- `pg_cron` in the main project calls it. A sleeping service can miss the first call, so each run is
  called again a few minutes later; a run that has started or finished in its window is not repeated.
- The "hourly" group runs every 3 hours, so that the jobs service uses about 80 of the 750 hours.
- The call waits for a moment in a table that every database login can read (a Supabase limit). So it
  holds no secret: only a signature for one group that is good for five minutes.
- Each run pings Healthchecks.io with its exit code and nothing else. A failed or missing run emails
  the owner.

### 5.3 Deletion ledger and backups

They live in a second Supabase project, `vault`, so restoring the main one cannot rewind them. The
API and the jobs do not get its secret key, which skips every rule. Each signs in there as a user
limited by storage policies:

| User | Ledger | Backups |
|---|---|---|
| API | add | nothing |
| jobs | add, read, delete | delete those older than 7 days |
| backup | nothing | add |

The existing Supabase ledger code is reused with this sign-in. The Google Cloud code from M4a
(`app.storage.google` and its settings) is removed; git keeps it. The backup's encryption, contents
and restore rehearsal stay as in the first design. The daily writes should also keep both projects
from pausing; this is watched in the first two weeks.

### 5.4 Sign-in and who may join

- Codes come from a Gmail account made only for Spendish. Its app password is stored in Supabase
  only. Changing that account's password stops the emails; the runbook says so.
- New sign-ups are switched off. The owner adds each tester's email address in Supabase's dashboard.
  Others see a clear "invite only" message. This protects the free limits, since the app's file can be
  passed on.
- Google sign-in stays off until its client IDs exist.

### 5.5 Deploying

`deploy-staging.yml` is started by hand from `main` and waits for the owner's approval in GitHub. It
pushes migrations, publishes the image, asks Render to deploy that digest, and calls the health check.
If the check fails, it deploys the previous digest. Migrations only go forward, as before.

### 5.6 Giving testers the app

- `android-release.yml` builds an APK signed with our own release key. The owner keeps two copies of
  the key, off the laptop: without it no update can ever be installed over the old app.
- The owner sends testers a private link. Updates are installed by hand; the "update required" screen
  opens that link.
- The package ID becomes `app.spendish`. It needs no domain.
- From 2027 Android will ask that apps from outside the Play Store come from a registered developer.
  Google's limited account for up to 50 devices is free. It is made when India's date is known.
- The privacy notice and the account-deletion steps are on GitHub Pages.
- The four Maestro flows of the first design stay.

### 5.7 Privacy notice

It names Supabase, Render (Singapore: invoices are processed outside India), Google (sign-in emails)
and GitHub (the notice page). Healthchecks.io gets no personal data. The 7-day backup window stays.

## 6. What testers will notice

- An upload after a quiet time can take over a minute.
- Installing needs Android's "allow from this source" step.
- Sign-in emails come from a `gmail.com` address.

## 7. What the owner does

1. Make accounts, with no card: Supabase, Render, Healthchecks.io, and a new Gmail address. If one of
   them asks for a card, stop; the design is looked at again.
2. Type the secrets into the providers' pages, never in chat.
3. Keep the encryption keys and the release key in a password manager.
4. Approve the notice, with a name and a grievance address.
5. Add the testers' email addresses.

## 8. Order of work

| Step | Contents | Needs from the owner |
|---|---|---|
| 1. Trial | A throwaway deploy with made-up data settles "not known yet" in section 3 | The accounts |
| 2. M4b code | 5.1 to 5.3, waking in the app, invite-only message, tests, threat model, runbooks | Nothing |
| 3. M4b hosted | Projects, logins, schedules, deploy, deploy checks, restore rehearsal | Secrets, notice |
| 4. M4c | Signed APK, page, Maestro flows, full check on the owner's phone, testers | Release key, testers |

Each pull request passes the full gate and a security review before the merge.

## 9. Done when

1. With the laptop off, a phone installs the APK and completes sign-in, consent, upload, correction,
   export and account deletion.
2. A second account cannot read the first one's rows or files, and an address that was not invited
   cannot sign up.
3. Every schedule has run by itself, and a job made to fail and a job made to be missed each sent an
   email.
4. The restore rehearsal passed and its steps are written down.
5. No provider has a payment card.

## 10. Risks

| Risk | Answer |
|---|---|
| The system-call filter does not work on Render | Found in step 1. Parsing never runs unprotected; hosting is decided again |
| A sign-up asks for a card | Stop and decide again |
| Free terms change | The image runs on any container host, and the backup restores into any Postgres |
| The 750 hours run out | Usage is looked at weekly. Until next month reading still works; uploads and jobs do not |
| Render objects to scheduled waking | Its pages neither allow nor forbid it. We wake it only for real work, never just to keep it awake |
| A tester passes the app on | Sign-up is by invitation |
