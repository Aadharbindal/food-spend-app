# Breach runbook

What the owner does when a personal-data breach is suspected: detect, contain, rotate keys,
restore if needed, and notify under the DPDP Act 2023 and the DPDP Rules 2025. Foundation spec
7.6 ("Breach readiness") and M2c-2 spec 7 call for it; the threat model
(`docs/security/threat-model.md`) lists the assets and controls. This is an operating guide, not
legal advice: check the Rules text in force when a breach happens.

Nothing is hosted yet (M4). Steps that depend on the hosted setup say so; the owner fills in the
PLACEHOLDER items before staging.

## 0. Contacts and records

- Owner and on-call: [PLACEHOLDER: name and phone, kept outside the repository].
- Grievance contact shown to users: the notice's grievance address (`docs/legal/privacy-notice-v1.md`, section 7).
- Supabase, Render and Google (Gmail) support: [PLACEHOLDER: links and account ids, set up in M4b].
- Keep an **incident log** from the first minute: time (IST and UTC), what was seen, who did
  what. The DPDP report to the Board (section 6) is built from it. Keep it outside the
  repository; it may hold personal data.

## 1. Detection

Watch `public.security_events` (kept 1 year). Each row has `event`, `at`, `request_id`, and for
account events the caller's `subject_hash` (never an email); job events carry `details` (counts
and ids, plus the merchant's old name for `merchant_name_cleared`; at most 2 KB, never customer
personal data). Signs to look for:

| Event | Normal | Look into |
|---|---|---|
| `auth_failed` | A few per day (expired tokens) | A burst: token forging or a stolen-token replay. The API answers 429 after 20 a minute from one address (writing no more events), so a flood shows as many addresses or as 429s in the request log. Limits at the edge are SP7 |
| `export_requested` | Rare; at most 5 per account per day (rate limit) | Many accounts exporting in a short time, or one account at the limit every day: a stolen token or account takeover |
| `account_deleted` | Rare | A burst: stolen tokens used to delete accounts (each needs a sign-in within 5 minutes) |
| `pdf_viewed` | Users viewing their PDFs | A burst from few subjects |
| `pdf_rejected` | Occasional bad uploads | A burst: someone probing the parser with crafted files |
| `order_deleted`, `invoice_deleted` | User actions | A burst across many accounts |
| `job_run` | One per scheduled job run that changed data (`details.command`, `details.counts`) | Missing runs (the schedule stopped), a job no one scheduled, or unusual counts (for example a large `sweep-orphans` `deleted` or `purge-pdfs` `purged`) |
| `feedback_resolved`, `merchant_name_cleared` | Only when the owner ran the tool | Any the owner did not run: someone holds the jobs' login |

Other signals:

- `fsa-jobs sweep-orphans` reporting `skipped_unknown_shape`, or `purge-deletion-ledger`
  reporting `failed`: something other than this app wrote to a bucket.
- `fsa-jobs rewrap-keys --dry-run` reporting `failed`: a wrapped key does not open under its kid.
- Supabase dashboard: logins to the project, new API keys, changed Auth settings, database
  roles you did not create.
- API logs (JSON, redacted) with unexpected 5xx bursts or error classes.
- A report from a user or a third party to the grievance contact.

`security_events` is append-only for the API's role (`fsa_api` has no UPDATE or DELETE), and
only `fsa_jobs` may purge it (events older than 1 year). Events you see were not removed by a
compromised API host; a compromised jobs host or Supabase account could remove old ones.

## 2. Containment

Do the first three at once when a breach is likely; then rotate what may be exposed (section 3).

1. **Start the incident log and the DPDP clock** (section 6): note the time the breach became
   known.
2. **Stop the bleeding.** Depending on what is affected:
   - a compromised API host: take it offline (stop the service), keep a disk snapshot for the
     investigation;
   - a compromised jobs host or login: disable the jobs' login role
     (`alter role <login> nologin`) and stop
     the timers (section 5, step 1);
   - a leaked backup login or backup key: disable the login (`alter role <login> nologin`), stop
     the backup schedule, and follow section 3.5;
   - a leaked key: rotate it now (section 3); do not wait for the investigation;
   - a stolen user token: it works until it expires (Supabase token lifetime). Revoke the
     user's sessions with Supabase Auth's admin tools (sign the user out everywhere).
3. **Preserve evidence.** Export the relevant `security_events` rows and API logs before any
   retention job could purge them: pause `purge-security-events` until the incident is closed.
4. **Do not delete accounts, Auth users or Storage objects by hand** while cleaning up. Use
   `DELETE /v1/me` or `fsa-jobs finish-deletions` only (`docs/ops/jobs-runbook.md`, section 3).
5. Find the scope: which accounts (by user id or subject hash), which data categories, which
   time window. Use `security_events` (`request_id` ties an event to the API's log lines and to
   a job run).

## 3. Key rotation

The keys and where they live: the API host's environment (`api/.env` or the host's secret
store) and the jobs' env file (`api/.env.jobs`). Every rotation updates **both**, then restarts
the API and lets the next job runs pick up the file.

### 3.1 Supabase service-role (secret) key

Used for Storage and the Auth admin API, by the API and the jobs.

1. In the Supabase dashboard, create a new secret API key.
2. Set `SUPABASE_SERVICE_ROLE_KEY` to it in the API's and the jobs' environment; restart the
   API.
3. Check an upload and a `fsa-jobs sweep-orphans --dry-run` work.
4. Revoke the old key in the dashboard.

### 3.2 Supabase JWT signing key

The API verifies tokens against the project's JWKS (asymmetric algorithms only) and refreshes
the JWKS when it sees an unknown `kid`, at most once a minute.

1. In the Supabase dashboard's JWT signing keys settings, create a new signing key and make it
   the current one (follow Supabase's procedure for the plan in use).
2. The API picks the new key up from the JWKS on the first token signed with it; no restart is
   needed.
3. Revoke the old key. Each API instance caches the JWKS for up to 10 minutes
   (`JWKS_CACHE_TTL` in `app/api/auth.py`), so tokens signed with the revoked key keep verifying
   until its cache expires. **After revoking a leaked key, restart every API instance at once**
   (or, if the key did not leak, wait 10 minutes); only then do tokens signed with it stop
   verifying. Whether users must then
   sign in again depends on Supabase's refresh tokens, which may mint new access tokens under
   the new key; check Supabase's rotation documentation (an owner check listed in the privacy
   notice draft). If sessions themselves may be compromised, also revoke them.

### 3.3 Master key (`INVOICE_MASTER_KEYS`, `ACTIVE_MASTER_KID`)

Master keys wrap each user's data key (DEK); DEKs seal the PDFs and snapshots. The DEK and its
`dek_id` never change in a rotation, so no blob or snapshot is re-encrypted.

1. Generate a new key (`api/.env.example` shows how) and add it to `INVOICE_MASTER_KEYS` under
   a new kid, **keeping the old kid in the map**.
2. Set `ACTIVE_MASTER_KID` to the new kid in the API's and the jobs' env; restart **every** API
   instance. New DEKs are wrapped under the new kid from then on.
3. Run `fsa-jobs rewrap-keys --dry-run`, then `fsa-jobs rewrap-keys`. Exit 1 (`failed` above 0)
   means a row's kid is not in the map or its key does not unwrap it: stop and investigate
   before going on.
4. **Removal rule:** remove the old kid from `INVOICE_MASTER_KEYS` only when every API instance
   runs with the new active kid **and** a later `fsa-jobs rewrap-keys --dry-run` reports
   `would_rewrap` 0 and `failed` 0. A first run with no failures is not enough: a key made under
   the old kid during the run, or behind the run's cursor, is not visited, and removing its kid
   would make that user's PDFs and snapshots unopenable.
5. Keep the removed key in an offline secret store until the backup window has passed: a
   restore (section 5) brings back `user_keys` rows wrapped under it. After such a restore, put
   it back in the map and run `rewrap-keys` again.

If the old master key itself leaked, every DEK wrapped under it must be assumed exposed to
whoever also has the database (`user_keys`) and the bucket. Re-wrapping protects future
backups, not copies already taken; treat it as a breach of the PDFs and snapshots (section 6).

### 3.4 HMAC key (`CONSENT_HMAC_KEYS`, `ACTIVE_HMAC_KID`)

The HMAC key pseudonymises the email in `consent_audit`, `account_subject_hashes` and
`security_events`. Rows store the kid they were made with.

1. Generate a new key and add it to `CONSENT_HMAC_KEYS` under a new kid, **keeping the old
   kids**: the export, the deletion and the consent gate match hashes under every kid in the
   map. A kid removed from the map makes the rows hashed under it unfindable (they are no
   longer found by an export or marked by a deletion), so keep old kids for as long as
   `consent_audit` keeps rows made with them (3 years after their last event).
2. Set `ACTIVE_HMAC_KID` to the new kid in the API's and the jobs' env; restart the API.
3. Effect on users: new consent rows use the new kid. If an old kid is ever retired, an account
   that has not consented since the rotation fails the consent gate and is asked to consent
   again.

If the HMAC key leaked together with the database, the subject hashes can be tested against
guessed email addresses: treat the consent audit and security events as exposed pseudonymous
data.

### 3.5 Backup key and login (`BACKUP_KEYS`, `ACTIVE_BACKUP_KID`, a login in `fsa_backup`)

Each opens everyone's data: the login reads the whole database, and the key opens every backup
sealed with it.

1. **Login:** give it a new password (or create a new login in `fsa_backup` and drop the old one)
   and update the backup job's `DATABASE_URL`.
2. **Key:** generate a new one (`api/.env.backup.example` shows how), add it to `BACKUP_KEYS` under
   a new kid and set `ACTIVE_BACKUP_KID`. Store the owner's copy outside the cloud accounts.
3. Run the backup job once and check that it exits 0. Only then, **if the key leaked, delete the
   backups sealed with it** (the kid is in their names), in the vault project's dashboard.
4. Remove the old kid once no backup of that name is left (7 days at most).
5. Look in the vault project's logs for downloads from the `backups` bucket (the free plan keeps
   them for a short time only, so look at once). The backup's and the jobs' users cannot download a
   backup less than 7 days old; whoever has the dashboard or the project's secret key can. A leaked
   key together with a downloaded backup, or a leaked login that was used, is a breach of all orders, emails and sign-in records (section 6).

### 3.6 The vault's users, the jobs' signing key and Gmail

- **A vault user** (`VAULT` in the API's, the jobs' and the backup's settings): set a new password
  for that user in the vault project (Authentication), sign the user out, and change the setting.
  In the vault's files the API's user can only add ledger entries. Like any signed-in user it could
  also change its own password, which locks the API out: account deletions then fail part-way until
  the daily `finish-deletions` finishes them. The jobs' user can read and remove them: compare the
  ledger with the `account_deleted` events. A false entry matters after a restore, when
  `replay-deletions` deletes the account it names.
- **`JOBS_SIGNING_KEY`**: set a new one in the job server's settings and in the main project's Vault
  (`jobs_signing_key`). With the old one, someone could only start jobs that are safe to repeat.
- **The Gmail account**: change its password and make a new app password in the main project's SMTP
  settings. Changing the password alone stops the sign-in emails.

## 4. After containment

- Check the threat model's residual risks (`docs/security/threat-model.md`, section 3) against
  what happened, and add what was learned.
- Resume paused jobs (`purge-security-events`) only after the evidence is exported.
- Re-enable the jobs' login with a new password if it was disabled.

## 5. Restore from a backup, then replay deletions

A database restore rewinds every table, `consent_audit` and `profiles` included, so accounts
deleted after the backup come back. The deletion ledger (one object per deleted account: the
user id and the deletion time) survives it: hosted, it is in the vault, a second
Supabase project, not part of the database.

The backups are ours (`fsa-backup`, nightly, kept 7 days): the schemas `public`, `auth` and
`supabase_migrations`, sealed with a key from `BACKUP_KEYS`. The invoice PDFs are not in them.
Steps 2 to 4, step 7 and the four jobs of step 8 were rehearsed on 2026-12-28 with a real backup,
the real vault and an empty local stack: an account deleted after the backup came back with the
restore, `replay-deletions` deleted it again, and every row of the other account was the same as on
the live database. Not rehearsed: a new hosted project as the target, stopping the live services (step 1) and starting
them again (the rest of step 8), and steps 5, 6 and 9.

1. Stop the API: suspend its service in Render. Stop the timers, in the main project's SQL editor:
   `select cron.unschedule(jobname) from cron.job where jobname like 'jobs %';`
2. Download the newest backup from before the damage, keeping its name
   (`<UTC time>-<key id>.dump.sealed`): the name is part of the seal. The programs' own users
   cannot download it; use the vault project's dashboard.
3. Open it on a computer with an encrypted disk, with an env file that holds only `BACKUP_KEYS`
   (the owner's copy of the key):
   `fsa-backup open <file> --out restore.dump --env-file <env file>`. A changed name, a wrong key
   or a damaged file is refused.
4. Restore it with `pg_restore` (version 17) into the target database: a new project, or an empty
   local stack for a rehearsal (its `postgres` user has no more rights than the hosted one).
   - Put the schema there first, with the migrations of the commit that was live. Its Auth must be
     as new as the backup's: compare `select max(version) from auth.schema_migrations;`.
   - Then restore the data alone. The triggers must be off, and `postgres` may turn them off only
     inside the session: as a connection option it is refused.

     ```bash
     pg_restore -l restore.dump | grep -v schema_migrations > list.txt
     (echo "set session_replication_role = replica;"
      pg_restore --data-only --no-owner -L list.txt -f - restore.dump) |
       psql "$TARGET_URL" -v ON_ERROR_STOP=1 --single-transaction -q -o /dev/null
     ```
   - Then **delete `restore.dump`** and the downloaded file: the first holds everyone's data in the
     clear.
5. Make sure `INVOICE_MASTER_KEYS` holds every kid the restored `user_keys` rows use (section
   3.3, step 5) and `CONSENT_HMAC_KEYS` every kid the restored rows use.
6. Compare the ledger's entries with the `account_deleted` events and with what is known since the
   backup: an entry without a deletion behind it is false, and step 7 would delete that account.
7. **Mandatory:** `fsa-jobs replay-deletions --dry-run`, then `fsa-jobs replay-deletions`. It
   deletes again every account the ledger names whose Auth user is back. Exit 1: run it again;
   if a `failed` count stays, investigate before reopening.
8. Run `fsa-jobs finish-deletions`, `reset-stuck`, `purge-pdfs` and `sweep-orphans`, then start
   the API and the timers again (run `supabase/hosted/schedules.sql`). A new project also needs its
   two Vault secrets (`jobs_url`, `jobs_signing_key`), its logins and its Auth settings.
9. Record in the incident log what the restore rewound (the backup point), and how many
   accounts `replay-deletions` deleted again.

## 6. The DPDP clock and notifications

Under the DPDP Rules 2025 (Rule 7), on becoming aware of a personal data breach the data
fiduciary must:

- **inform each affected user without delay**, in plain language: what happened (nature,
  extent, timing and location), the likely consequences for them, what we are doing about it,
  what they can do to protect themselves, and who to contact;
- **inform the Data Protection Board without delay** with a description of the breach (its
  nature, extent, timing, location and likely impact);
- **within 72 hours** of becoming aware (or a longer period the Board allows on a written
  request), give the Board a **detailed report**: updated facts, the events and reasons that led
  to it, the measures taken to mitigate the risk, what is known about who caused it, the
  remedial measures taken to prevent a repeat, and a report on the intimations made to the
  affected users.

The clock starts when the breach becomes known (section 2, step 1). Record every notification
(time, channel, content) in the incident log. How the Board takes reports (its portal or
address) is checked before launch: [PLACEHOLDER: the Board's reporting channel].

### 6.1 Template: intimation to an affected user

> Subject: Important: a security incident affecting your account
>
> We are writing to tell you about a security incident that affects your data in the app.
>
> **What happened:** [nature of the breach; when it happened and when we found it; which
> systems].
>
> **What data was involved:** [the categories, for example: your email address; your order
> history (restaurants, items, amounts); the invoice PDFs you uploaded (encrypted; whether the
> keys were also exposed)].
>
> **What this may mean for you:** [likely consequences, for example targeted phishing emails].
>
> **What we have done:** [containment and key rotation; what was fixed].
>
> **What you can do:** [for example: be careful with emails claiming to be from us; sign out
> and sign in again; you can export or delete your data in the app at any time].
>
> **Contact:** [the grievance contact]. You may also complain to the Data Protection Board of
> India.

### 6.2 Template: first intimation to the Board (without delay)

> Data fiduciary: [legal name, address, contact].
> Date and time the breach became known: [IST].
> Description: [nature of the breach; extent (number of users, data categories); timing (when it
> started and ended, if known); location (systems and region)].
> Likely impact on users: [assessment].
> Immediate measures: [containment so far].
> A detailed report follows within 72 hours.

### 6.3 Template: detailed report to the Board (within 72 hours)

> 1. Reference to the first intimation (date and time).
> 2. Updated description: nature, extent, timing, location; the number of affected users and
>    the data categories.
> 3. The events, circumstances and reasons that led to the breach.
> 4. Measures taken or proposed to mitigate the risk (containment, key rotations, restores).
> 5. What is known about the person or cause behind it.
> 6. Remedial measures to prevent a repeat.
> 7. The intimations made to affected users: when, how many, through which channel, and a copy
>    of the text.
> 8. Contact for follow-up.
