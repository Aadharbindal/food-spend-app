# Privacy notice

Version: v3

This notice describes how the Spendish app handles personal data. The app shows this text, and
records your consent against its version label and the SHA-256 of its exact text; any change to the
text needs a new hash, and a material change asks you to consent again.

English now; a Hindi version will be offered before the public launch.

## 1. Who we are and what this notice covers

Spendish ("we") helps you understand what you spend on food delivery and quick commerce by reading
the invoices you upload and, if you set it up, the order emails you forward. The data fiduciary
is the app's owner: Aadhar Bindal, B-220 Residential Colony, Industrial Area, Sitapura, Jaipur 302022, India.

This notice is written for the Digital Personal Data Protection Act, 2023 and the Digital
Personal Data Protection Rules, 2025 of India. It explains what we collect, why, how long we keep
it, who processes it for us, and how you exercise your rights.

## 2. Who may use the app

**You must be 18 or older.** The consent screen asks you to confirm this, and the app stops if
you do not. If we learn that an account belongs to someone under 18, we delete it.

**Upload only your own orders.** An invoice names the person who ordered and may show their
address. Upload only invoices for orders you placed yourself. We do not keep the name, address
or phone number printed on an invoice in your order history (section 3).

## 3. What we collect, why, and how long we keep it

| Data | Why we need it | How long we keep it |
|---|---|---|
| Your email address (held by our sign-in provider) | To sign you in and to identify your account | Until you delete your account, or after 3 years with no activity (see "Inactive accounts") |
| Your password, if you set one. Our sign-in provider keeps only a one-way code made from it (a hash), from which nobody can read the password; the app does not keep it | To sign you in without a code | Until you change it or delete your account |
| The original invoice PDF you upload, encrypted | To read your order, to let you view it, and to re-read it when the reader improves | 30 days after upload, then deleted. If you report a problem with an invoice and choose to keep its PDF for checking, it is kept until the report is resolved, and never more than 60 days after you made that choice |
| A redacted copy of the invoice ("snapshot"), encrypted | To re-read the invoice with a better reader after the PDF is gone. The customer's name, address and phone are removed first; if that cannot be checked, no snapshot is stored | For the life of the order; deleted with the order, the invoice or your account |
| An order email you have Gmail forward to your Spendish address, with the bills attached to it, encrypted. We keep the sender, subject, date and contents of the email, not the address it was sent to. Only emails that Swiggy or Toing signed and that say an order was delivered are kept; any other email sent to your address is dropped without being stored | To add the order by itself | The same as an invoice PDF: 30 days, and the redacted copy for the life of the order |
| Your Spendish address for order emails: a one-way code of it (a hash), when it was made, and when an order last came | To know whose order an email is | Until you stop orders by email, make a new address or delete your account |
| The link Gmail sends to your Spendish address to ask whether you may forward to it | So that you can confirm it in the app | 1 day, or until the first order comes |
| Sign-in records kept by our sign-in provider (Supabase Auth): the IP address and the device or browser (user agent) of each sign-in session, its log of sign-in events (which can hold an IP address), and sign-in times. If you use Sign in with Google, also the profile details Google sends in its sign-in token (such as your name, email, profile picture link and Google account id); the app itself does not use them | To sign you in, keep you signed in, and protect your account | With your account; the provider's log of sign-in events for 1 day |
| Orders, items, prices, fees, discounts, taxes, restaurant or store name, and the city the restaurant is in (from the restaurant's address on the invoice; the rest of that address is not kept) | To show your spending | Until you delete them or your account, or after 3 years with no activity |
| Your corrections to an order | To keep your corrections, and an audit of what changed | As above |
| Feedback you send about an invoice (the field and an optional note) | To fix reading errors | As above. Deleting the invoice deletes its feedback too, and so does the automatic removal of an invoice that could not be read (next row) |
| An invoice that could not be read ("failed" upload record: no PDF, no order data) | To tell you the upload failed and why | 90 days, then deleted |
| Your consent records (`consent_events`: which notice version you accepted, when, and that you confirmed you are 18+) | To show that you consented | With your account |
| Pseudonymous consent evidence (`consent_audit`, see below) | To prove consent was given, also after an account is deleted | 3 years after its last event (consent given, withdrawn, or account deleted) |
| Your consent history (`account_subject_hashes`: the pseudonymous codes of the email addresses you consented under, and when) | To find all your consent evidence if your sign-in email changes | With your account |
| Usage limits (`rate_limits`: counters per action) | To protect the service from abuse | With your account; each counter resets with its time window |
| Last-activity time | To find inactive accounts | With your account |
| Security events (`security_events`, see below) | To detect and investigate misuse and breaches | 1 year, then deleted |
| API access logs kept by our API host (one line per request: time, method, path (which can hold a record id), status, duration and a request id; no email, token, file name or invoice content) | To run the service and investigate errors and misuse | 7 days, then deleted |
| On your phone: the name you want to be called, if you give one, and the monthly budget you set (encrypted; neither is ever sent to us); whether the app lock is on, whether amounts are hidden, and the day and time of your weekly reminder (encrypted; never sent to us); the saving goal you set and the weeks in which you said you ordered nothing (encrypted; never sent to us); whether your weekly reminder shows amounts (encrypted; never sent to us); your Spendish address for order emails (encrypted); your acceptance of this notice; while you sign in with an email code, your email address and the time the code was sent (encrypted); while you are signed in, your sign-in session (encrypted: your account id, your email address, sign-in details from Supabase and Google, and the tokens that keep you signed in); if you use Sign in with Google, which Google account you chose (kept by Google's own software on the phone); copies of invoice PDFs waiting to upload, with their file names; fingerprints of the last 500 files you shared to the app (codes computed from their content; no names and no content); a short list of the shared files that did not fit on the phone (fingerprint and your account id); a copy of an original PDF you opened; the file made by "Export my data"; and the spreadsheet of your orders and the picture of a month, when you make them to share | To greet you by name, to show how much of your budget is left and how your goal goes, to show you your address for order emails, to lock the app, hide amounts and remind you as you chose (your phone checks your fingerprint, face or PIN; we never see it), to send your consent once you sign in, to let you leave the app to read the code, to keep you signed in, to upload your invoices one after another (also after the app was closed), to keep an old share from being added again or reaching another account, to let you share again a file that did not fit, to show you the original, and to hand your export, spreadsheet or picture to the app you choose | The name, the budget, the saving goal, the weeks without orders, your address for order emails and the settings for the lock, hidden amounts and reminder stay after you sign out, for when you come back; they are cleared when you delete your account in the app or remove the app, or replaced when another account on the phone sets its own. The reminder itself stops when you sign out. The acceptance is cleared once it is sent to us after sign-in, or when you sign out. The email address and time are cleared when you sign in or change the address, and otherwise an hour after the code was sent (if the app is closed then, when you next open it). The session and the Google choice are cleared when you sign out or your session ends. A PDF waiting to upload is deleted once it is uploaded, when you cancel it or when you sign out, and otherwise 24 hours after you added it. The fingerprints stay after you sign out, so that an old share never reaches another account; the oldest go when there are more than 500 (a larger single share is remembered whole), and all of them when you remove the app or clear its data. A file leaves the short list when you share it again, and the list is deleted when you sign out. A PDF you opened is deleted when you next come back to the app or start it, or sign out. The export file is deleted when you next start the app, when you come back to it 10 minutes or more after sharing the file, when you make a new export, or when you sign out. The spreadsheet and the picture are deleted in the same way. A file whose time runs out while the app is closed is deleted when you next open it. A copy you saved or sent to another app is no longer in our hands |
| The deletion record (`deletion-ledger`, see below) | To make sure a deleted account stays deleted after a backup restore | 37 days after the deletion |
| Backups of the database that we make every night, encrypted | To recover from failures | 7 days (see "Backups") |

We do **not** store your address, your phone number, or the customer name printed on an
invoice in your order history.

**Inactive accounts.** If you have done nothing in the app for 3 years (no upload, consent,
correction or feedback), your account and its data may be deleted. Before that we send a warning
to your email at least 48 hours in advance. (This warning and deletion are not built yet; until
they are, nothing is deleted for inactivity.)

**Restaurant names.** When at least two different users' invoices print the same restaurant
name, that name becomes visible to other users as shared reference data. A restaurant's trading
name is not your personal data, and it never shows who ordered there.

**Pseudonymous consent evidence.** The consent audit does not hold your email. It holds a keyed
hash (HMAC) of your email, made with a secret key that lives outside the database, together with
the notice version, whether you confirmed you are 18+, and when consent was given, withdrawn, or
your account deleted. It is kept for 3 years after its last event, so we can show that consent
was given even after your account is gone.

**Security events.** We log security-relevant actions: failed sign-in tokens, data exports, PDF
views, rejected uploads, order, invoice and account deletions, and our own maintenance jobs.
An event holds the event name, a time, a request id, and, for events about your account, the
pseudonymous code of your email (never the email itself). Some events also hold a small
details field (at most 2 KB): for maintenance jobs, the job name and how many items it handled;
for resolved feedback, the feedback id; for a cleared restaurant name, the restaurant's id and
its old name. The details never hold your email, your name, your order contents or your
feedback notes. Security events are kept for 1 year.

## 4. Re-reading invoices

When we improve the invoice reader, we may re-read your invoices to correct your history. **We
never change an order you corrected yourself**, and we never replace a reading with a worse one.
Re-reading needs either the original PDF (kept 30 days) or the redacted snapshot; an invoice
with neither cannot be re-read and stays as it is.

## 5. Who processes your data for us

| Processor | What it handles | Where |
|---|---|---|
| Supabase (database, file storage, sign-in; the deletion record and the backups are in a second project) | All app data, your email, the encrypted PDFs and snapshots, the deletion record, the encrypted backups | Mumbai, India (ap-south-1) |
| Google (Sign in with Google, if you use it) | The identity token at sign-in | Global |
| Google (Gmail, which sends the sign-in codes) | Your email address and the one-time code. The sent emails stay in our Gmail account until we delete them | Global |
| Render (runs our server) | Your requests while they are handled, your invoice PDFs and the order emails while they are read and encrypted (they are not kept there), your IP address, and the redacted API access log described in section 3 | Singapore, **outside India** |
| CloudMailin (Dynamic Edge Software Ltd, United Kingdom), only if you set up orders by email | Every email sent to your Spendish address: it receives the whole email, including your name and address where the order email shows them, and passes it to our server. For 60 days it keeps the sender, the recipient, the subject, the time, and whether we took it. Its own providers are Amazon Web Services, Heroku, Crunchy Data and OpenAI | European Union, United States or Asia Pacific, **outside India** |

`docs/legal/processors.md` lists each processor's data processing terms.

## 6. How we protect your data

- PDFs and snapshots are encrypted with a key that is unique to you. That key is itself
  encrypted with a master key kept outside the database. Deleting your account deletes your
  key, your PDFs and your snapshots from the live systems. Copies in backups are covered in
  section 9.
- Your orders are readable only by you (row-level security), through the app.
- Logs never hold your email, tokens, file names, PDF text, order contents or feedback notes.

## 7. Your rights and how to use them

- **Access (export).** "Export my data" in the app gives you every record we hold about your
  account as a file, including the list of PDFs we still hold and until when.
- **Correction.** You can correct an order's details in the app. Each change is recorded.
- **Erasure.** You can delete an order, an invoice, or your whole account in the app.
  Deleting your account needs a recent sign-in. It removes your PDFs, snapshots, orders and
  every other record linked to your account, deletes your encryption key and your sign-in
  account, and marks your consent evidence as "account deleted". Only the pseudonymous consent
  evidence (3 years), the security events (1 year), the API access logs (7 days), the sign-in
  provider's log of sign-in events (1 day), CloudMailin's record of the emails you forwarded
  (60 days), the deletion record and backups (section 9) remain,
  for the periods stated.
- **Stopping orders by email.** "Stop orders by email" in the app ends your address at once. The
  orders it brought stay until you delete them. Delete the filter in Gmail too.
- **Withdrawing consent.** The app cannot work without reading your invoices, so withdrawing
  consent means deleting your account. The app offers "Export my data" first.
- **Grievance.** Write to the grievance contact below. We answer within 90 days.
- **Nomination.** You may nominate a person to exercise your rights if you die or become
  unable to. Write to the grievance contact to register a nominee.
- **Complaint to the Board.** If you are not satisfied with our answer to a grievance, you may
  complain to the Data Protection Board of India.

Grievance contact: Aadhar Bindal, spendish.app01@gmail.com

## 8. If your sign-in email changes

Our sign-in provider lets an account change its email address. If that happens, the app asks
you to accept this notice again before it shows your data; the new consent is recorded under
your new address. Until you consent again, the app does not let you export your data. You can
still delete your account at any time without consenting again. Your export and your account
deletion find your consent evidence under every address you consented with, and never another
person's.

If we replace the secret key that makes the pseudonymous codes, you may also be asked to accept
the notice again.

## 9. Deleted accounts and backups

**Backups.** Every night we make a copy of the database: your orders, your email and your sign-in
records. It is encrypted with a key of its own before it leaves our server, and is deleted after
7 days. Your invoice PDFs are not in it. After you delete your account, your data can remain in
these backups until they are deleted. Backups are not used for anything but recovery. If we ever
restore from a backup, we delete your account again (next paragraph).

**The deletion record.** When you delete your account we write a deletion record outside the
database: your account's random user id and the time of deletion, nothing else (no email, no
hash). If we ever have to restore the database from a backup, we use these records to delete
again every account the restore brought back. Each record is kept for 37 days (the 7 days of a
backup plus 30), after which no restore can bring your account back, and is then removed.

## 10. Breaches

If a breach affects your personal data, we tell you without delay, and we report it to the
Data Protection Board as the Rules require.

## 11. Changes to this notice

Each version of this notice has a version label. If we change it in a way that matters, the app
asks you to accept the new version before it continues.
