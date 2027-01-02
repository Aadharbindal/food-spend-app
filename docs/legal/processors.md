# Processors

The vendors that process personal data for the app, as listed in the privacy notice
(`docs/legal/privacy-notice.md`, section 5) and foundation spec 7.7. This is a working list
for the owner, not a legal opinion: before staging, the owner reads and accepts each vendor's
data processing terms, checks every link below still points to the current version, and
records the date accepted.

| Vendor | Service | Data categories | Region | Data processing terms | Status |
|---|---|---|---|---|---|
| Supabase, main project | Postgres database, Storage, Auth, and the timers that start the jobs (no personal data in their calls) | All app data: profiles, orders, items, charges, corrections, feedback, consent records and the pseudonymous `consent_audit`, `security_events`; Auth's records: the account email, sign-in sessions (IP address, user agent), Auth's log of sign-in events (can hold an IP address; kept for 1 day on the free plan, and not written to the database), sign-in times, and for Google sign-in the profile details from Google's token; the encrypted PDFs and snapshots (bucket `invoices`) | Mumbai, India (`ap-south-1`) | Supabase DPA: https://supabase.com/legal/dpa | Project made on 2026-12-28 |
| Supabase, vault project | Two private Storage buckets, kept apart so that a restore of the main project cannot rewind them | The deletion ledger (a user id and a deletion time per deleted account); the database backups, sealed with our own key and deleted after 7 days | Mumbai, India (`ap-south-1`) | As above | Project made on 2026-12-28 |
| Google | Sign in with Google | The identity token at sign-in, with the profile details Google sends (such as name, email, profile picture link and Google account id). Supabase Auth keeps those details (owner check: the exact fields on the hosted project); the app's own tables hold none of them, and the app uses only the email | Global | Google API Services User Data Policy: https://developers.google.com/terms/api-services-user-data-policy; Google Cloud data processing terms: https://cloud.google.com/terms/data-processing-addendum | Planned (M3 app sign-in) |
| Google (Gmail) | Sends the sign-in codes, from an account made only for Spendish | Email address, the one-time code; the sent emails stay in that account until deleted | Global | [PLACEHOLDER: which Google terms cover a free account; owner check] | Planned; set up in M4b |
| Render | Runs the FastAPI service, and a second service for the `fsa-jobs` jobs and the nightly backup | Request data in transit (tokens, uploaded PDFs while they are parsed and sealed, the caller's IP address); the services' logs (time, method, path, status, duration, request id; no email, token or file content), kept for 7 days on the free plan; the keys and logins in the services' settings | Singapore, **outside India** | Render DPA: https://render.com/dpa (it supplements the terms of service; Render's price page lists it for the free plan) | Planned; set up in M4b |
| CloudMailin (Dynamic Edge Software Ltd, UK) | Receives the order emails users forward and posts them to our API | Whole order emails in transit (name, delivery address and phone number where the email shows them, the attached bills); for 60 days the sender, recipient, subject, time, sending server and our answer. Sub-processors: Amazon Web Services, Heroku, Crunchy Data, OpenAI ("analysis and content detection"; its answer of 2027-01-02: at present not the contents of received emails, which it does not store; the metadata may be, to watch for abuse) | EU, US or Asia Pacific, **outside India**; not ours to choose on the free plan | [PLACEHOLDER: terms accepted, date] | Free account made on 2027-01-02; named in notice v3; switched off until it is set up on the live service |

Notes:

- **Supabase Storage** holds every PDF and snapshot only in sealed (AES-256-GCM) form, in the
  bucket `invoices`, under a per-user key that Supabase never sees unwrapped (the master key
  lives on the API host and the jobs host).
- **The deletion ledger** must survive a database restore, so the hosted one is in the
  vault, a second Supabase project (`docs/security/breach-runbook.md`, section 5).
- **Backups.** Supabase's free plan has none; ours are kept 7 days (`BACKUP_WINDOW_DAYS=7`). The
  notice says so.
- **Healthchecks.io** gets the exit code of each job run and no personal data, so it is not a
  processor. **GitHub** will serve the notice's public page, and holds no user data.
- **Data transfer outside India.** Render handles invoices in Singapore. Google's sign-in and
  Gmail are global. The DPDP Act allows transfer
  except to countries the Government restricts; the owner re-checks that list before launch.
- **Sub-processors.** Each vendor's own sub-processor list is part of its terms; the owner
  checks it when accepting them.
