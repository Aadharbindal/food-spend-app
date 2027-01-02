# Deploy runbook

How the hosted projects are set up once, how a release goes out, and how to go back. Design:
`docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md`. Nothing here may cost money: if a
page asks for a payment card, stop.

**Being done.** Sections 1.1 and 1.2 are being followed for real since 2026-12-28; correct the rest
while doing it.

Secrets are typed by the owner, straight into the page that needs them, and kept in a password
manager. They never go into chat, the repository, a workflow file or a log.

## 1. Setting up, once

### 1.1 Two Supabase projects

The free plan allows two active projects. Region for both: Mumbai (`ap-south-1`).

**Main project**

1. When creating it: Data API on, "Grant API access to new tables automatically" **off**.
   Authentication: new sign-ups on, "Confirm email" **on** (section 1.5); code length 6 (it starts at 8), life 1 hour. SMTP is
   `smtp.gmail.com`, port 465, with the Spendish Gmail address and its app password. Only then can the
   templates be edited: "Magic link or OTP" and "Confirm sign up" get
   `supabase/templates/sign-in-code.html` and the subject "Your Spendish sign-in code".
2. Logins, in the SQL editor **after** the first deploy (section 1.4) has made the group roles. One
   each, with a long random password. Do not save the query:
   `create role spendish_api login password '...' in role fsa_api;`
   and the same for `spendish_jobs` in `fsa_jobs` and `spendish_backup` in `fsa_backup`.
3. Database settings: download the CA certificate. Render gets it as the secret file
   `supabase-ca.crt`.
4. The database address is the **session pooler's** (port 5432): Render has no IPv6. The user there
   is `<login>.<project ref>`, and the address ends in
   `?sslmode=verify-full&sslrootcert=/etc/secrets/supabase-ca.crt`.

**Vault project**

1. When creating it: Data API **off** (only Auth and Storage are used). Authentication: turn off new
   sign-ups.
2. Run `supabase/hosted/vault.sql` in the SQL editor.
3. Add three confirmed users (Authentication, "Add user"), one each for the API, the jobs and the
   backup. Give each its role as the head of `vault.sql` says.

### 1.2 GitHub

Settings, Environments, new environment `staging`: the owner as required reviewer, deployment from
`main` only. Its secrets:

| Secret | From |
|---|---|
| `SUPABASE_ACCESS_TOKEN` | Supabase account, access tokens: only the main project, read only on "Project settings", "API keys", "API key secrets" and "Connection pooling" (without the last one the migrations fail with "IPv6 is not supported"). Its access cannot be changed later. It expires after 90 days |
| `SUPABASE_DB_PASSWORD`, `SUPABASE_PROJECT_REF` | The main project |
| `API_DEPLOY_HOOK`, `JOBS_DEPLOY_HOOK` | Each Render service's settings (section 1.4) |
| `API_URL`, `JOBS_URL` | Each Render service's address, with no slash at the end |

### 1.3 Healthchecks.io

One project with four checks, named as in `docs/ops/jobs-runbook.md`, section 6, each with that
schedule in UTC and one hour of grace. The project's ping key goes to the job server.

### 1.4 The first deploy, and Render

1. Actions, `deploy-staging`, "Run workflow" on `main`, and approve it. It publishes the image and
   applies the migrations, and then **fails at "Deploy"**: there is no service yet. If it stops at
   "Publish the image" with `denied`, run it again: GitHub refused the very first push of the package
   once.
2. In GitHub's packages, make `spendish-api` public. It holds the public code and no secret.
3. Make the logins (section 1.1, main project, step 2).
4. In Render, make two web services from the existing image
   `ghcr.io/aadharbindal/spendish-api:<commit>`: region Singapore, instance type **Free** (it is not
   the one selected at first), auto-deploy off. No health check path for the API: the probe cannot
   send the header that `/v1/health` wants.

| | API | Job server |
|---|---|---|
| Command | The image's own | `fsa-jobs-server` |
| Settings | Every required one of `api/.env.example`, `VAULT` with the API's user, `MAX_CONCURRENT_PARSES=1`, `MAX_WAITING_PARSES=1`, `PARSE_TIMEOUT_SECONDS=45` | `JOBS_SIGNING_KEY`, `HEALTHCHECKS_PING_KEY` |
| Secret files | `supabase-ca.crt` | `supabase-ca.crt`; `jobs.env` (`api/.env.jobs.example`, the jobs' login and vault user, the same keys as the API); `backup.env` (`api/.env.backup.example`, the backup's login and vault user) |

   In both env files set `DEPLOYMENT=hosted`. `jobs.env` also needs `MAX_CONCURRENT_PARSES=1`,
   `MAX_WAITING_PARSES=1` and `PARSE_TIMEOUT_SECONDS=45`, or every job stops at its start. The Supabase key is the new secret key, not
   `service_role`.
5. Add the hooks and addresses to GitHub (section 1.2) and run `deploy-staging` again. It must end
   green.
6. In the main project put `jobs_url` and `jobs_signing_key` in Vault, then run
   `supabase/hosted/schedules.sql`.

Generate a key of 32 random bytes with
`python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"`: one for each of
`INVOICE_MASTER_KEYS`, `CONSENT_HMAC_KEYS`, `BACKUP_KEYS` and `JOBS_SIGNING_KEY`. Copies of the first
three belong in the password manager: without them no invoice and no backup can be opened.

### 1.5 Accounts

Anybody may sign up, up to 100 accounts (`public.account_limit()`; a new migration changes it). In
the main project, **after** the deploy that brings the migration `account_limit`, and in this order:

1. Authentication, Hooks: "Before user created" runs the Postgres function
   `public.limit_new_accounts`.
2. Authentication, Email: "Confirm email" on, passwords of 8 characters or more, "Secure password
   change" on, and the current password required for a change, as in `supabase/config.jsonc`.
3. Only then allow new sign-ups. To stop them in a hurry, turn that off again.

"Confirm email" must never be off: without it a password could be set for somebody else's address.

### 1.6 Checks after the first deploy

This list is for any new set-up, so it stays unticked here. What the deploy of 2026-12-28 showed, and
what is still open, is in `docs/PROGRESS.md`.

- [ ] A phone signs in, consents, adds a made-up invoice and sees the order (this parses in the
      sandbox and writes to the database).
- [ ] With new sign-ups off, or at the limit of accounts, a new address is told so; a known one
      still signs in.
- [ ] A second account sees nothing of the first one's.
- [ ] The grant and bucket checks of pgTAP `001` and `004`, run against the main project, hold.
- [ ] 21 requests with a made-up token within a minute from one network end in 429, and a phone on
      another network still gets 401: the limit counts the client's own address.
- [ ] Each vault user can do its part and nothing else; anyone else can do nothing.
- [ ] Deleting an account adds a ledger entry in the vault.
- [ ] `select private.call_jobs('daily');` and `'backup'` each send a ping; a backup is in the vault.
- [ ] A check that is made to fail, and one that is made to be missed, each send an email.
- [ ] The restore has been rehearsed (`docs/security/breach-runbook.md`, section 5). To look into the
      database with the backup's login, `set role fsa_backup` first: without it every table looks empty.
- [ ] Render's page of usage and Supabase's show the free plan and no payment method.

### 1.7 Orders by email

Off until `INBOUND_EMAIL` is set. First: notice v3 is deployed (section 2, step 3) and the app that
shows it is out. Neither our address at CloudMailin nor the header goes into the repository.

1. Make a header value of at least 32 random characters and keep it with the other secrets.
2. Render, the API only: add `INBOUND_EMAIL` as `api/.env.example` shows, "Save only", then run
   `deploy-staging`.
3. CloudMailin: format "Raw", target `https://<the API>/v1/inbound-email`, and the same value as its
   `Authorization` header.
4. Check, in this order: without the header the route answers 401, not 404; in the app "Orders
   by email" shows and makes an address; Gmail's question arrives there (so the `+word` is kept); a
   real order email becomes an order with the amount paid; CloudMailin's list shows it as taken.
5. To switch it off: remove the setting, "Save only", `deploy-staging`. Emails are then refused.

## 2. A release

1. The change is merged to `main` and CI is green.
2. Actions, `deploy-staging`, "Run workflow", approve. It checks the image, applies new migrations,
   deploys the image by digest and waits until both services answer as this commit.
3. A new privacy notice: change its version and hash in the API's settings **and** in `jobs.env`
   before the app that shows it goes out.
4. Render deploys again when a setting or a secret file is saved, and then takes the image named in
   the service, which is an old one, not the image deployed last. So save such changes with "Save
   only" and run `deploy-staging` right after them, every time.

## 3. Going back

When the new release does not come up, the workflow deploys the one before by itself and fails. To
go back later: in Render, each service's "Events" has a rollback to an earlier deploy. Then move the
tag `live` too, or the next failed deploy goes back to the bad one:
`docker buildx imagetools create --tag ghcr.io/aadharbindal/spendish-api:live ghcr.io/aadharbindal/spendish-api:<commit>`.
Migrations are
never taken back; each fits the release before it.

## 4. Looking after it

- **Weekly:** Render's hours (750 a month for all services of the account together) and Supabase's
  database and storage size.
- **A quiet week** pauses a Supabase project. The jobs' daily writes should prevent it; a paused one
  is started again in its dashboard.
- **At a limit** the service stops until the next month. The app still shows what is in the
  database; uploads wait on the phone.
- **Gmail:** changing the account's password stops the sign-in emails until a new app password is
  set in the main project.
