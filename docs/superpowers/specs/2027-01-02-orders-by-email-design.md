# Orders by email

Status: server and app built on 2027-01-02, switched off (`INBOUND_EMAIL` unset). The owner chose CloudMailin
on 2027-01-02. Open points are at the end.

## Why

Saving an email as a PDF and uploading it is the most work the app asks for. Once set up, an order
should appear by itself.

## How it works for the user

1. In the app: "Add orders by email" shows an address made for this account.
2. In Gmail, on a computer: add that address under Forwarding. Google sends a confirmation link to
   the address; the app shows a button that opens it.
3. A Gmail filter forwards only the order emails of Zomato, Swiggy and Toing. The app gives the text
   to paste into it.

Google describes this only for a computer, not for the Gmail phone app. Forwarding a single email by
hand is not read yet: its page is rebuilt by the mail program and the signature is lost, and no
sample of one was seen.

## Receiving, for free

| Service | Free plan | Fits |
|---|---|---|
| CloudMailin | 10,000 emails a month, 512 KB each, no card | yes: posts each email to our API |
| Mailtrap inbound | part of a 4,000-a-month plan, no card | no: bodies kept 3 days, one address |
| Cloudflare Email Routing | free | no: needs a domain of our own, which costs money |

CloudMailin it is, pending the open points. Its address takes a `+word`, so each account gets its own
word. When our API answers with a 5xx it refuses the email for now and the sender tries again, so a
sleeping server loses nothing.

## Rules

- **The address is a secret.** 128 random bits, kept as a hash, replaceable and removable in the app.
- **A forged email must not become an order.** The webhook asks for a secret header over HTTPS. An
  email forwarded by a filter must carry a valid DKIM signature of the delivery app; others are dropped.
- **Only order emails are read.** Any other email is dropped unread and uncounted, except Google's
  confirmation, of which only the link is kept, for a day, and only if it leads to Google.
- **Nothing personal is kept**: the same rule as for PDFs. The email itself is sealed like a PDF and
  deleted after 30 days.
- **No double orders**: emails go through the same ingest as PDFs, so a bill uploaded later joins.
- **Limits** per account and day, and consent is checked as for an upload.

## What changes

- API: `POST /v1/inbound-email` (webhook), endpoints to make, replace and remove the address.
- Database: a table of addresses (hash, account), in the export and the account delete.
- Parsers: a small reader turns the email's HTML into the labelled lines that the PDF of the same
  email gives today, and the rules after that stay the same. The attached bills go to the readers
  that exist.
- App: the set-up page, and the guide.
- Legal: a new processor that sees whole emails, in the US or the EU. The privacy notice, the list of
  processors and the threat model change, and every user is asked for consent again. The same change
  names the goal, the quiet weeks and "Show amounts" of `2027-01-02-your-week-design.md`.

## What the real emails are like

One original of Swiggy and one of Toing were looked at on 2027-01-02.

- One HTML part with a plain table of labels and amounts, and the order's bills as PDFs attached
  (three and two). So one forwarded email brings the amount paid and every bill.
- 236 KB and 151 KB, under CloudMailin's 512 KB. A larger one would be refused; the app's guide keeps
  the PDF way for that.
- Signed with DKIM by `swiggy.in` and `toingit.com`, over the body, the sender, the date and the
  subject. That is what proves a forwarded one is real.
- The attachments are declared `application/octet-stream`: what is in them decides, not the name.

Swiggy and Toing come first. Zomato follows once an original of its email was seen.

## Open points

1. An original Zomato order email: none exists in the owner's mailboxes. Zomato stays with PDFs.
2. Answered on 2027-01-02: at present CloudMailin neither stores the contents of received emails nor
   shares them with OpenAI. "At present": if its policy changes, the notice has to follow.
3. The wording of the notice: approved by the owner on 2027-01-02 (v3).
4. To be seen live: whether `envelope[to]` keeps the `+word`, and Google's confirmation email.

## What CloudMailin says about itself

Read on 2027-01-02; the free account exists, without a card or a subscription.

- It posts the email unaltered (format "Raw": the fields `message` and `envelope[...]`), with an
  `Authorization` header of our choice. A 4xx refuses the email for good, a 5xx for now. It does not
  say how long it waits for an answer. That `envelope[to]` keeps the `+word` is still to be tested.
- It keeps sender, recipient, subject, time, message ID, the sending server and our answer for 60
  days. Of the contents of received emails its policy lists nothing that is kept, but it does not say
  outright that nothing is.
- Servers in the EU, the US or Asia Pacific. Choosing the region needs a domain of our own.
- Its sub-processors: Amazon Web Services, Heroku, Crunchy Data, and OpenAI for "analysis and content
  detection". Asked on 2027-01-02, it answered that this does not cover the contents of received
  emails, which never reach a disk; the metadata may be shared to watch for abuse.
- Until our server can receive, the address answers 404, so every email to it is refused.

## How the server takes an email in

- The email is one more kind of file of an order: the same claim, sandbox, sealing, ingest, 30 days
  and deletes as a PDF. `invoices` gets a column that says which of the two it is, because an email
  cannot be opened as a PDF. The attached bills go in as PDFs, one by one.
- The order of the checks: the secret header, the size, the account's word, its consent, its limit for
  the day, the signature. Only then is the email read, in the sandbox.
