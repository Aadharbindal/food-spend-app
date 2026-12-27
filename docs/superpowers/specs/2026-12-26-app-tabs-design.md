# The fuller app: menu, Orders, Dish, Insights, Account

Approved by the owner on 2026-12-26 from the sample `docs/design/m3/screens/tabs-1.png` to
`tabs-3.png` (made-up numbers). It extends the M3 spec
(`2026-12-22-m3-android-app-design.md`); its rules on motion, colour, text and errors stay.

## Why

Home felt unfinished: no sign of whose account it is, Settings behind a bare icon, and every order
of every month in one long list. The user should choose what to see.

## What

| Screen | What it does |
|---|---|
| Menu | Home, Orders, "+" (adds invoices), Insights, Account; 3D icons, on every tab |
| Home | Greeting and avatar (opens Account); a month button that everything on the page follows; total, change (the running month against the same days of the month before), chart; orders, fees and cost of an order; top dishes; order days; the 5 newest orders and "See all" |
| Month picker | Every month since the first order with its total, and "All months together" |
| Orders | Search by dish or restaurant, one month or all, newest / oldest / most expensive first, only over ₹500 |
| Dish | Total, how often, what one time less a month saves, the price of a plate, where from |
| Insights | A month: how it adds up day by day against the month before and where it is heading, where it went (restaurants, dishes), its fees by kind. The habits: "Order less often" slider with the saving in a year, one time less a month by dish, fees by size of order, the weekdays, the most expensive order and the longest break |
| Account | Avatar, name, email, totals, Settings (3D gear), edit name, how to get invoices |
| Name | Asked once after sign-in, can be skipped |

## Decisions

- **The name stays on the phone** (encrypted, `expo-secure-store`), with the ID of the user it
  belongs to. It is never sent to us, so there is no new column, export or delete step. It goes with
  sign-out, so it is asked again after the next sign-in. The privacy notice says so.
- **A dish is its printed name** (case and spaces ignored) until the normalisation engine of
  sub-project 3. A search finds every spelling with the words in it.
- **All item lines are read**, not only those of six months: search and the picker need them. Paged
  as before.
- **Top dishes are those of the month chosen** (they were those of six months).
- **The chart** (owner, 2026-12-27, after three samples) is a stack of glossy plates for each of six
  months, the month chosen in emerald. All plates are worth the same round amount, said above them, so
  that the highest stack has at most 14. A tap or a slide picks a month for the whole page. The six
  are the last six, or the block of six before when the month chosen is older: picking never moves them.
- **Where a month is heading** is what was spent so far / days so far x days, from the seventh day and
  the third order on.
- **Rows** light up with round corners past their text while pressed; every bottom sheet closes when
  it is dragged down.
- **How often** (Insights): the orders of the last 90 days, or since the first order, at least four
  weeks. Said per week from 2 a week, else per month from 2 a month; with less there is no saving to
  show. The saving is orders left out x the average order of those days x 52 or 12.
- **A dish's saving**: shown from 3 orders in the last 90 days: 12 x what the dish costs an order.
- **The price of a plate** is the unit price of the variant ordered most, by month, so a half plate
  never looks like a price cut.
- **A search over dishes** adds up only the matching dishes. Orders found only by their restaurant
  are listed with their whole amount and are not in that sum.
- **The menu is drawn by each tab's screen** (`TabScreen`), so a bottom sheet covers it.
- **The 3D icons stand upright**, seen from the front (owner, 2026-12-26; the sample's were tilted).
- **About a tenth smaller than the sample** (owner, 2026-12-27): text, buttons, photos, the chart and
  the menu; nothing under 12. Home's top dishes fit above the menu on the owner's phone.
- **The "+" has no white shine; the name's ball keeps its own** (owner, 2026-12-27).
- **From the opening film to Home** (owner, 2026-12-27, after a sample): Welcome carries the name, its S the logo itself;
  "Your data", signing in and the name are steps 1 to 3 with a bar and a way back on top.
  Your data says side by side what we take and what we leave out. Sign in has the logo with dishes
  going round it, the code an open envelope and a button to the phone's email app; both stay, small,
  while the keyboard is up, unless the window is short or the text large. The box of the next digit
  is emerald with a caret. A new sign-in is confirmed ("You're in") for about two seconds before the
  app opens; whoever signs in again to delete the account does not see it.
- **Links are small glass pills**, never underlined (owner, 2026-12-27): `TextLink`, everywhere. The word
  that ends a banner is emerald.
- The sample's "PDFs kept for 30 days" row on Account is left out: it led nowhere, and Settings
  already has the count.

## Files

- `app/src/lib/`: `summary` (a period), `dishStats`, `habits`, `insights`, `orderSearch`, `profileName`.
- `app/src/ui/`: `haptics`, `StatTile`, `motion/useSheetDrag`, primitives `Pill`, `Avatar`, `StepSlider`, `Glow`,
  `PressableRow`, visuals `SpendPlates` (Home), `RunChart` (Insights), `DishOrbit` and `Envelope`
  (sign-in), `StepHeader`.
- `app/src/features/`: `tabs/`, `orders/` (Home, Orders, Dish, the month picker), `insights/`,
  `account/`.
- `app/src/app/(main)/(tabs)/` and `(main)/dish.tsx`.

## Tests

Pure rules in `src/lib` first; each screen for its content, empty, loading, offline and error
states, large text and screen-reader names; the real routes for the menu, the name step and
sign-out. Then every screen on the owner's phone.
