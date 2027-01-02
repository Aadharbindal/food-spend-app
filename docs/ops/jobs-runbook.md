# Jobs runbook (`fsa-jobs`)

How to run, schedule and troubleshoot the maintenance jobs (M2c-2 spec sections 5 and 6). The
code is `api/src/app/jobs/`; `uv run fsa-jobs --help` and `uv run fsa-jobs <command> --help`
are the reference for flags. `fsa-jobs scheduled hourly|daily|weekly` runs every job of
that cadence (section 4, "Scheduled") one after the other; hosted, the job server starts it
(section 6).

## 1. How to run a job

```sh
cd api
uv run fsa-jobs <command> [--env-file PATH] [--dry-run] [--batch-size N] [command options]
```

- **Env file.** `--env-file` defaults to `.env.jobs` in the working directory (run from `api/`).
  It holds the API's settings (the same `Settings` class) with the jobs' own `DATABASE_URL`;
  copy `api/.env.jobs.example` to `api/.env.jobs` (gitignored) and fill it in. Locally the login
  is `fsa_jobs_local` (`supabase/seed.sql`). Every hosted environment creates its own login role
  in `fsa_jobs` with a secret password, outside the migrations. The key maps
  (`INVOICE_MASTER_KEYS`, `CONSENT_HMAC_KEYS`), `SUPABASE_SERVICE_ROLE_KEY`,
  `STALE_PROCESSING_SECONDS` and `BACKUP_WINDOW_DAYS` must hold the same values as the API's.
  Variables set in the environment win over the file.
- **Never point the jobs at the API's login.** `purge-security-events` and
  `purge-consent-audit` need `fsa_jobs` and stop with exit 2 under `fsa_api`.
- **`--dry-run`** reports what a run would do (`would_*` counts) and changes nothing.
- **`--batch-size N`** (default 500, at least 1): candidates selected per batch. It is used by
  `purge-failed`, `purge-pdfs`, `sweep-orphans`, `finish-deletions`, `rewrap-keys` and
  `reparse`. It is ignored by `reset-stuck` (one `UPDATE`), `purge-security-events` and
  `purge-consent-audit` (one function call each), `replay-deletions` and
  `purge-deletion-ledger` (each lists the ledger once), `purge-backups` (one listing), and the owner tools
  (`resolve-feedback`, `clear-merchant-name`, `inactivity-report`).
- **One run at a time.** Each command takes a session advisory lock,
  `pg_try_advisory_lock(hashtext('fsa-jobs:<command>'))`. A second run of the same command while
  one is running does nothing and reports `already_running` (exit 0). Different commands may run
  at the same time.

### The backup (`fsa-backup`)

A program of its own, run nightly, because it needs what no job should have: a login that reads
the whole database (a member of `fsa_backup`) and the backup keys. Its settings are in
`.env.backup` (copy `api/.env.backup.example`); it holds none of the app's keys.

```sh
uv run fsa-backup run                              # dump, seal, upload
uv run fsa-backup open <sealed file> --out <file>  # breach runbook, section 5
```

`run` needs `pg_dump` 17 on the PATH (the image has it) and a user in the vault, so it runs only on
the hosted setup. It prints the same kind of summary line, with the same exit codes as in
section 2. Exit 1 means **there is no new backup**: `pg_dump` failed, the dump is over 45 MiB (the free
plan takes files up to 50 MB), or
the upload was refused. Its error output is not logged, as it may quote data; run `pg_dump` by hand
to see the cause.

## 2. Output and exit codes

Every job prints **exactly one JSON line on stdout**, so `fsa-jobs scheduled` prints one per job.
A job that fails does not stop the next one, and the group exits with the worst code of its jobs:

```json
{"command": "purge-pdfs", "outcome": "ok", "counts": {"purged": 12}, "seconds": 1.42}
```

`inactivity-report --ids` adds `"ids"` (the user ids) **inside that same object**; there is no
second line. Logs are JSON lines on stderr. Neither carries an email, a name, item or merchant
text, a feedback note, a storage path, a key, a token or PDF bytes; ids are UUIDs only. A run's
`run_id` is the `request_id` of its log lines and of the security events it writes.

| Exit | Outcome | Meaning |
|---|---|---|
| 0 | `ok` | Every item succeeded, or there was nothing to do |
| 0 | `already_running` | Another run of the same command holds the lock; this run did nothing |
| 1 | `partial` | At least one item failed (a `failed` count, or a job's own failure count, such as `purged_blob_left` or `not_found`). The other items were handled |
| 1 | `error` | An error ended the run outside any item (for example the database was unreachable or a candidate query failed). The summary line is still printed |
| 2 | `config_error` | The settings did not load (missing or malformed value), or a permission error (a missing grant, for example the jobs run with the API's login). The log names the error class only |
| 2 | (none) | A usage error (an unknown option, `--batch-size 0`, an id that is not a UUID): the CLI prints its usage message on stderr and **no summary line** |

A run that changed data (and was not a dry run) writes one `job_run` security event with
`details = {"command", "counts"}`. The owner tools write their own event instead (below).

## 3. What to do on a non-zero exit

- **Exit 1, `partial`.** Read the counts to see which items failed, then the stderr log lines
  with the run's `request_id` for the error classes. Every job is idempotent and handles each
  item in its own transaction, so the items that succeeded stay done; the failed ones are picked
  up by the next scheduled run. Act if the same failure repeats on two runs in a row (section 4
  lists the usual cause per job).
- **Exit 1, `error`.** Check the database and Supabase are reachable and the env file points at
  the right project, then run the command again by hand.
- **Exit 2, `config_error`.** Fix the env file (the log names the setting's error class, never
  its value) or the role grants. Check `DATABASE_URL` uses a login in `fsa_jobs`.
- **Exit 2 with no summary line.** Fix the command line (see `--help`).
- **`already_running` on every run.** A previous run is still going or hung. Find it through
  `pg_locks` (`locktype = 'advisory'`) joined to `pg_stat_activity`, and restart
  the job server if it is a hosted one; stop only that run.

**Never delete an Auth user, a profile or a Storage prefix by hand.** An account is deleted only
through `DELETE /v1/me` or `finish-deletions`. Both write the deletion-ledger entry and run
every step in order; a hand-made delete skips the ledger (so a restore brings the account back
and `replay-deletions` cannot find it) and can leave the consent audit unmarked. To finish a
stuck deletion, run `finish-deletions`.

## 4. The commands

### Scheduled

| Command | Cadence | What it does | Counts | Usual failure and what to do |
|---|---|---|---|---|
| `reset-stuck` | Hourly | Fails upload rows left `processing` for `STALE_PROCESSING_SECONDS` or longer (one `UPDATE`, the claim predicate the upload uses). A late attempt then gets `ClaimLost`; its blob is left to `sweep-orphans` | `reset`, `would_reset` | Database error only: check connectivity |
| `sweep-orphans` | Hourly | Deletes invoice blobs no `invoices.storage_path` names and older than `STALE_PROCESSING_SECONDS` (from the later of the name's attempt time and Storage's `created_at`). A name of another shape is reported, never deleted | `deleted`, `kept_named`, `kept_young`, `skipped_unknown_shape`, `would_delete`, `failed` | `failed`: a Storage batch delete failed; the blobs stay for the next run. `skipped_unknown_shape` above 0: something other than this app wrote to the bucket; investigate (breach runbook, detection) |
| `purge-confirm-links` | Hourly | Removes the links Gmail sent to confirm an address for order emails, a day after they came (one `UPDATE`) | `purged`, `would_purge` | Database error only: check connectivity |
| `purge-pdfs` | Daily | Deletes each PDF once `public.pdf_held_until` says it is no longer held (30 days after upload, or longer while an open feedback pin holds it, at most 60 days from the pin). Marks the row, commits, then deletes the blob. Skips tombstoned accounts. The snapshot stays | `purged`, `purged_blob_left`, `held_again`, `already_gone`, `skipped_tombstoned`, `would_purge`, `failed` | `purged_blob_left`: the row is purged but the Storage delete failed; the next `sweep-orphans` takes the blob, nothing else to do unless it repeats. `failed`: nothing changed for that invoice; the next run retries |
| `purge-failed` | Daily | Deletes failed upload rows uploaded more than 90 days ago (their `parse_feedback` goes with them) | `purged`, `would_purge` | Database error only |
| `finish-deletions` | Daily | Finishes account deletions tombstoned more than 1 hour ago: runs the deletion steps again with the email Auth holds now, and writes the ledger entry. An Auth user already gone counts as done | `finished`, `would_finish`, `failed` | `failed`: a step raised (Storage, Auth or the ledger put); the earlier steps stay done, and the next run finishes the rest. If it repeats, check Storage and the Auth admin API |
| `purge-backups` | Daily | Removes the database backups the vault shows as older than 7 days; the vault's rules decide the age | `removed`, `would_remove`, `failed` | `failed`: a backup was shown and not removed, or an object has no backup's name and was kept. Run it again; if it stays, look at the bucket and at `supabase/hosted/vault.sql` |
| `purge-deletion-ledger` | Daily | Removes ledger entries whose deletion time is older than `BACKUP_WINDOW_DAYS` + 30 days | `removed`, `kept`, `already_gone`, `would_remove`, `failed` | `failed`: an entry that is not a user id or whose body is not a deletion time; it is kept. Something other than this app wrote to the bucket: investigate |
| `purge-security-events` | Weekly | Deletes `security_events` older than 1 year, through a function only `fsa_jobs` may execute (the age is fixed inside it) | `purged`, `would_purge` | Exit 2: the env file uses the API's login |
| `purge-consent-audit` | Weekly | Deletes `consent_audit` rows 3 years after `greatest(granted_at, withdrawn_at, account_deleted_at)`, through a function only `fsa_jobs` may execute | `purged`, `would_purge` | Exit 2: as above |

### On demand

| Command | When | What it does | Counts | Notes |
|---|---|---|---|---|
| `replay-deletions` | **Mandatory after any database restore** (breach runbook, section 5) | Lists the ledger and deletes again every account the restore brought back (its Auth user exists). Keeps each entry's first deletion time. The hosted ledger is outside the database, so a restore does not rewind it | `replayed`, `already_gone`, `would_replay`, `failed` | Run `--dry-run` first to see how many accounts came back. `failed`: an entry that is not a user id, or a deletion step raised; run again |
| `reparse [--order ID]` | After a parser release | Re-parses the orders of invoices an older parser read. Never touches a corrected order; never takes a worse parse. An invoice whose snapshot has no city (made before `zomato-invoice-2.6.0`) is read from its PDF while that is held, so run it within 30 days of the upload | `reparsed`, `skipped_corrected`, `skipped_worse`, `no_fit`, `skipped_no_source`, `skipped_tombstoned`, `already_gone`, `would_reparse`, `failed`; per invoice `no_source`, `no_order` | Run `--dry-run` first. `failed`: a snapshot that does not replay, a PDF that does not parse, sealed data that does not open, or an order changed under the run; the order is left as it was. `no_source` repeats on every run: re-parsing needs the PDF or a snapshot, and that invoice has neither |
| `rewrap-keys` | After a master-key rotation (breach runbook, section 3.3) | Re-wraps every DEK whose `master_key_id` is not `ACTIVE_MASTER_KID`. The DEK and `dek_id` do not change, so every blob still opens | `rewrapped`, `already_active`, `would_rewrap`, `failed` | `failed`: the row's kid is missing from `INVOICE_MASTER_KEYS`, or its key does not unwrap the row. **Removal rule:** remove the old master key only when every API instance runs with the new active kid **and** a later `rewrap-keys --dry-run` reports `would_rewrap` 0 and `failed` 0. A run with no failures is not enough |

### Owner tools (run by hand, never scheduled)

| Command | What it does | Counts | Notes |
|---|---|---|---|
| `resolve-feedback <feedback_id>` | Resolves a feedback report, releasing its PDF pin; the next `purge-pdfs` applies the normal rule. Writes `feedback_resolved` (`details = {"feedback_id"}`) | `resolved`, `already_resolved`, `would_resolve`, `not_found` | `not_found` exits 1 |
| `clear-merchant-name <merchant_id>` | Clears a merchant's published name and its name reports (R21), so two users must report a name again. Writes `merchant_name_cleared` (`details = {"merchant_id", "old_name"}`; the old name is written only there, never to the log or the summary) | `cleared`, `would_clear`, `not_found` | Answers `not_found` (exit 1) **both for an unknown id and for a merchant with no published name**; the exit code does not tell the two apart |
| `inactivity-report [--ids]` | Counts the live accounts whose `last_active_at` is more than 3 years old; with `--ids`, lists their user ids in the summary's `"ids"`. Changes nothing (the warning email and deletion come at SP7) | `inactive` | Read only; no event |

The owner tools write no `job_run`: their own event is their audit, written in the same
transaction as the change. A dry run does the change and its event in a transaction it then
rolls back.

## 5. Verifying a schedule

After setting up the schedule, check once that each job ran: its summary line in the
job server's log on Render, a ping in Healthchecks.io, and for a run that changed data, a `job_run` row in `security_events` with
`details->>'command'` equal to the command.

## 6. The hosted schedule

The free host has no scheduler. `pg_cron` in the main Supabase project calls the job server
(`fsa-jobs-server`, a Render service of its own), which runs one group at a time and sends its exit
code to Healthchecks.io. `supabase/hosted/schedules.sql` holds the times, in UTC:

| Group | Runs | When (UTC) | Healthchecks.io check |
|---|---|---|---|
| `hourly` | `fsa-jobs scheduled hourly` | Every 3 hours, at minute 7 | `spendish-hourly` |
| `daily` | `fsa-jobs scheduled daily` | 20:37 | `spendish-daily` |
| `backup` | `fsa-backup run` | 21:12 | `spendish-backup` |
| `weekly` | `fsa-jobs scheduled weekly` | Sunday 21:37 | `spendish-weekly` |

- The "hourly" group runs every 3 hours, so that both services stay within the free 750 hours.
- Each group is called again 5 minutes later, as the first call may only wake the server. A group
  that was asked for in the last 30 minutes is not started again.
- Each call is signed for its own group and is good for 5 minutes. The key is `JOBS_SIGNING_KEY` in
  the job server's settings and `jobs_signing_key` in the main project's Vault.
- The settings of the jobs and of the backup are two secret files of the service, `jobs.env` and
  `backup.env`. The server itself holds no database login.

**An email from Healthchecks.io** means a group failed or did not run:

1. Failed: read the job server's log on Render, then section 3.
2. Did not run: in the main project's SQL editor, look at the timers' last runs and at the answers
   (kept for about 6 hours):
   `select status, return_message, start_time from cron.job_run_details order by start_time desc limit 10;`
   `select status_code, timed_out, error_msg, created from net._http_response order by created desc limit 10;`
   401 means the two keys differ, or a clock is wrong. No rows means that the timers are not set:
   run `schedules.sql` again.
3. To run a group by hand: `select private.call_jobs('daily');` in the SQL editor. Within 30 minutes
   of the last request for that group nothing happens, also when it failed: wait, or restart the
   job server first.
