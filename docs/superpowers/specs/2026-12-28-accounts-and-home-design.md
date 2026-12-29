# Accounts and Home (version 0.2) design

Approved by the owner on 2026-12-28 as the clickable preview `docs/design/v02/preview.src.html`
(`python docs/design/v02/build.py ...` builds it). The preview fixes the look and the words; this
document fixes the behaviour. Where they differ, section 9 says so.

## 1. Why

Testers must be able to join without the owner adding their address, and to come back without going
through the sign-up steps again. The first thing the app shows, with and without orders, has to say
at once what it is for.

**Not in this version:** notifications, a weekly email, Swiggy, a paid plan, any card.

## 2. Ways considered

| Question | Chosen | Not chosen |
|---|---|---|
| Password sign-up | Code first (`signInWithOtp`), then `updateUser({password})` | `signUp({email, password})`: an address that already has an account gets no email and no answer, so the person is stuck |
| Who may join | Anyone, up to 100 accounts, by the free "before user created" hook | Invites (the owner adds every address); no limit (the free plans have one) |
| Where the budget lives | On the phone, with the name | On the server: a new table and endpoint for one number nobody else needs |
| Sample orders | Orders made up in the app, behind the same queries | Real rows in the account: they would have to be found and removed again |

## 3. Accounts at the service

- `public.limit_new_accounts(event)` refuses a new account from the 100th on
  (`public.account_limit()`). It counts only accounts with a proven address. The refusal is a 403
  with the message `account_limit_reached`.
- `supabase/config.jsonc`, and the same by hand on the hosted project: sign-ups on, email
  confirmation on, passwords of 8 characters or more, a recent sign-in and the current password are
  needed to change a password, except in a session opened by a code. The app changes a password only
  in such a session.
- The service itself ends every other session when a password changes, and drops a password that was
  set before the address was proven (both seen on the local service, 2.200.0). `api/tests/api/
  test_accounts.py` pins them, since the app relies on them.
- `user_metadata.password_set` says that the account has a password. It only chooses words and
  screens; nobody's rights depend on it.

## 4. The flows

| Flow | Steps |
|---|---|
| Sign up | Welcome → What we keep (consent) → email (or Google) → code → name and password → You're in → Home |
| Log in | Welcome → email and password (or a code, or Google) → You're in → Home |
| Forgot password | email → code → new password → You're in → Home |
| Change password (Settings) | code to the account's address → new password → Settings |

- `SentCode.for` says what a code is for: `signup`, `login`, `reset`, `change`, `confirm` (before
  deleting the account). It picks the screen that opens again when Android closed the app.
- A new phase `finishing` of the auth gate holds the app back while a password is still to be
  chosen: after a `signup` code for an account without one, and after a `reset` code. Whoever closes
  the app there is signed in, and can set the password in Settings.
- Signing up with an address that has a finished account just logs in.
- The name is asked in the sign-up only. After Google, or a sign-up that was left, the name step
  asks for it while the account is under an hour old. Logging in never asks.
- The name and the budget stay on the phone, encrypted, after signing out, so a returning user finds
  them. They go when the account is deleted or another account keeps its own.
- Password rules: 8 or more characters; not on a list of common ones, not the address, not one
  character repeated or a plain run (`12345678`). Checked in the app; the length also by the service.
- `log in` by code and `forgot` do not make accounts. "No account uses this email" tells whoever asks
  that an address has none; accepted, as before with invites.

## 5. You're in

The tile's frames are read while the user types (`preloadFrames`). The landing's sheen begins at
900 ms and takes 1700 ms, eased, and the screen stays 3000 ms from the landing's start, so the light
always finishes its way. The screen says when it is done; the gate no longer guesses with a timer,
and only gives up waiting after `signedInLongest`.

## 6. An empty Home

The laid table (3D, floating, a light passing over it), "Your plate is empty", "Add invoices", "Look
around with sample orders", "How to get your invoices". Orders and Insights show the same.

Sample mode lives in memory only. The four order queries answer with made-up orders, a banner on
every tab says "Sample orders, not yours" with "Add mine", and an order opened there offers nothing
that writes. It ends with "Add mine", an upload, a sign-out, or the app closing.

## 7. Home

From the top: greeting and month; the slip, with the light of the day behind the plate; the budget plate; the budget card; three facts; the tip; top
dishes; six months of plates; latest orders; order days.

- **Plate:** the emerald rim shows how much of the budget is used, from the top clockwise; red once
  it is over. In the middle "Spent", the sum, "of ₹9,000".
- **Light** (added 2026-12-29, preview `docs/design/v02/hometop.src.html`): it stands behind the
  plate and moves round it from left to right with the hour in India: emerald in the morning, white
  at noon, red in the evening, a grey moon with a few stars from eight to five. The plate's edge
  catches it.
- **Slip:** a paper curtain on a rail, as wide as the screen. It is drawn across from the left and
  then sways in the air. It says one true thing about today, whatever month is picked: days without
  an order, less or more than the month before at this point, what each day may still cost, or the
  weekday ordered on most. A tap pushes it aside and the next one comes. With "Reduce motion" it
  hangs still.
- **Without a budget** the plate measures against the usual month (the mean of the finished months
  shown) and says "usual ₹5,668"; the card offers "Set a budget". In the first month there is
  nothing to measure against: the rim stays dark.
- **Other months** measure against the same budget; the card then says how the month ended. All
  months together have no plate, only the sum.
- **Card:** "₹1,816 left", "₹454 a day until 31 December"; from 80% on it says so; over it
  "₹684 over", "Used up on 26 December".
- **Tip:** the habit that saves most (`dishHabits`), as one order less a week, per month. None: no
  card.
- **Budget:** ₹50 to ₹1,00,000; the slider runs from ₹0 to ₹15,000, further for a larger budget, in steps of ₹50;
  integer paise.

## 8. Small things

No step bars; `StepHeader` becomes `BackHeader`. The Home icon is drawn as tall as the others.

### Cities, discounts, an amount of one's own (added 2026-12-29, preview `docs/design/v02/places.src.html`)

- **Insights, Where it went:** Restaurants, Dishes and Cities, the last only with orders from two
  cities or more. A city opens Orders on that city and month. Orders whose city did not read are
  one row, "City not known", so the sums add up.
- **Insights, Discounts:** what they took off, on how many of the month's orders, their share of
  the full price, and the restaurants. Not there in a month without a discount. No coupon names:
  no invoice prints one.
- **Orders:** the filters are month, city, amount, "With a discount" and the sorting. The amount is
  set in a sheet (from ₹50 to ₹10,000, first ₹500), which says how many orders cost more. City and
  discount show only when there is something to choose. A row with a discount says what it saved
  in place of its fees.
- **Order:** the city after the platform, and what was saved beside the share of the fees.
- The city is the restaurant's, on each order. The rest of its address is dropped before anything
  is stored; the user's address is never read.

## 9. Different from the preview

- What a sum is made of (an order's food, fees, tax and discount; a month's fees and discounts) is
  one flat bar, round only at its two ends, without shading or stripes, as the owner asked on
  2026-12-29.
- The budget sheet says "Home tells you at 80% and when it is used up." There are no notifications.
- "Continue with Google" shows only once the client ID exists, as before.

## 10. Privacy

The notice changes: a password (kept by Supabase as a hash, never seen by us), the budget on the
phone, and how long the name stays there, and the city a restaurant is in. The new text needs the owner's word before it is used.
