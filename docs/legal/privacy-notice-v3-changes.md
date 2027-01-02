# What changes in the privacy notice (v2 to v3)

Status: approved by the owner on 2027-01-02 and in `privacy-notice.md`. It is in force once it is
deployed; everybody is asked for consent again then.

CloudMailin answered on 2027-01-02: at present the contents of received emails are neither stored nor
shared with OpenAI. It records the metadata and may share that to watch for abuse. The row in section
5 below says the same (what is kept for 60 days, and OpenAI by name), so the notice stays as approved.

## Section 1, first sentence

> … by reading the invoices you upload **and, if you set it up, the order emails you forward**.

## Section 3, the table

New rows:

| Data | Why we need it | How long we keep it |
|---|---|---|
| An order email you have Gmail forward to your Spendish address, with the bills attached to it, encrypted. We keep the sender, subject, date and contents of the email, not the address it was sent to. Only emails that Swiggy or Toing signed and that say an order was delivered are kept; any other email sent to your address is dropped without being stored | To add the order by itself | The same as an invoice PDF: 30 days, and the redacted copy for the life of the order |
| Your Spendish address for order emails: a one-way code of it (a hash), when it was made, and when an order last came | To know whose order an email is | Until you stop orders by email, make a new address or delete your account |
| The link Gmail sends to your Spendish address to ask whether you may forward to it | So that you can confirm it in the app | 1 day, or until the first order comes |

In the row "On your phone", added to what is kept there:

> … the saving goal you set and the weeks in which you said you ordered nothing (encrypted; never
> sent to us); whether your weekly reminder shows amounts (encrypted; never sent to us); your
> Spendish address for order emails (encrypted) …

They stay and go like the name and the budget.

## Section 5, a new processor

| Processor | What it handles | Where |
|---|---|---|
| CloudMailin (Dynamic Edge Software Ltd, United Kingdom), only if you set up orders by email | Every email sent to your Spendish address: it receives the whole email, including your name and address where the order email shows them, and passes it to our server. For 60 days it keeps the sender, the recipient, the subject, the time, and whether we took it. Its own providers are Amazon Web Services, Heroku, Crunchy Data and OpenAI | European Union, United States or Asia Pacific, **outside India** |

In the row "Render", added: "the order emails while they are read and encrypted".

## Section 7, erasure

> … CloudMailin's record of the emails you forwarded (60 days) …

is added to what remains for a while after an account is deleted.

## Section 7, a new right of its own

> **Stopping orders by email.** "Stop orders by email" in the app ends your address at once. The
> orders it brought stay until you delete them. Delete the filter in Gmail too.
