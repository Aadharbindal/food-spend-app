# Processors

The vendors that process personal data for the app, as listed in the privacy notice
(`docs/legal/privacy-notice-v1.md`, section 5) and foundation spec 7.7. This is a working list
for the owner, not a legal opinion: before staging, the owner reads and accepts each vendor's
data processing terms, checks every link below still points to the current version, and
records the date accepted.

| Vendor | Service | Data categories | Region | Data processing terms | Status |
|---|---|---|---|---|---|
| Supabase | Postgres database, Storage, Auth | All app data: profiles, orders, items, charges, corrections, feedback, consent records and the pseudonymous `consent_audit`, `security_events`; Auth's records: the account email, sign-in sessions (IP address, user agent), the Auth audit log (IP address), sign-in times, and for Google sign-in the profile details from Google's token; the encrypted PDFs and snapshots (bucket `invoices`) | Mumbai, India (`ap-south-1`) | Supabase DPA: https://supabase.com/legal/dpa | Planned; the hosted project is created at M4 |
| Google | Sign in with Google | The identity token at sign-in, with the profile details Google sends (such as name, email, profile picture link and Google account id). Supabase Auth keeps those details (owner check: the exact fields on the hosted project); the app's own tables hold none of them, and the app uses only the email | Global | Google API Services User Data Policy: https://developers.google.com/terms/api-services-user-data-policy; Google Cloud data processing terms: https://cloud.google.com/terms/data-processing-addendum | Planned (M3 app sign-in) |
| Email provider for OTP sign-in codes | Sending one-time sign-in codes | Email address, the one-time code | Per vendor | Chosen at M4 | Chosen at M4 |
| Google Cloud | Runs the FastAPI service, the `fsa-jobs` jobs and the nightly backup (Cloud Run); two private Cloud Storage buckets | Request data in transit (tokens, uploaded PDFs while they are parsed and sealed); the API access logs (time, method, path, status, duration, request id; no email, token or file content), kept 1 year; the deletion ledger (a user id and a deletion time per deleted account); the database backups, sealed with our own key and deleted after 7 days | Mumbai, India (`asia-south1`) | Google Cloud data processing terms: https://cloud.google.com/terms/data-processing-addendum | Planned; set up in M4b |

Notes:

- **Supabase Storage** holds every PDF and snapshot only in sealed (AES-256-GCM) form, in the
  bucket `invoices`, under a per-user key that Supabase never sees unwrapped (the master key
  lives on the API host and the jobs host).
- **The deletion ledger** must survive a database restore, so the hosted one is a Google Cloud
  Storage bucket outside the Supabase project (`docs/security/breach-runbook.md`, section 5).
- **Backups.** Supabase's free plan has none; ours are kept 7 days (`BACKUP_WINDOW_DAYS=7`). The
  notice says so when it is finalised in M4b.
- **Data transfer outside India.** Google's sign-in is global. The DPDP Act allows transfer
  except to countries the Government restricts; the owner re-checks that list before launch.
- **Sub-processors.** Each vendor's own sub-processor list is part of its terms; the owner
  checks it when accepting them.
