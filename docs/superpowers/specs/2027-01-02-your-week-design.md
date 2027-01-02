# Your week, a saving goal and a budget warning

Approved by the owner on 2027-01-02, from the clickable preview of 2026-12-29.

## Why

People open a spending app once and forget it. A short look back each week, a goal they chose
themselves and a warning while there is still money left are reasons to come back.

## Goals

- **Your week**: a page with a plate for each day, reached from a notification and from Insights.
- **A saving goal**: today's savings slider on Insights can become a goal, and the same card then
  shows how it goes.
- **A budget warning** after adding invoices, when they took the month past 80% or past all of it.

Not goals: anything made or sent by our server, a second budget, a page per past week, praise for
what the app cannot know.

## Rules

### What a week is

Monday to Sunday in India. On Saturday and Sunday the page is about the running week, on other days
about the last one that is over: a week with two days in it says nothing.

### Nothing is praised by mistake

The app knows only the orders whose invoices were added. A week without any is "Nothing added this
week", never "a week without ordering", until the user says "I didn't order". Such a week counts as
zero orders. It stops counting as said when an order of that week is added.

### The goal

- Made from the slider: the unit (week or month), the target, and the pace and the average order of
  that day. Those two stay as they were, or the saving would shrink as the user gets better.
- Periods count from the first whole one after the goal was made. One made on a Monday (or the 1st)
  counts that period.
- A period that is over and has orders, or was said to have none, counts: saved is
  (usual − orders) × average order, never under zero. One with nothing added is shown as open and
  adds nothing.
- The last four periods that are over are shown, and how many orders are left in the running one.
- "Change goal" brings the slider back; the old goal stays until a new one is made or it is removed.

### The notification

Takes the place of the weekly reminder, at the day and time the user set. A phone cannot work out a
text when it fires, so the texts are made ahead, each time the app opens or the orders change:

- the next one says how many orders were added to that week, and asks for missing ones;
- the seven after it ask only whether the user ordered. After eight weeks without opening the app
  it stops.
- Amounts only with "Show amounts", off at first: anybody can read a locked screen. They are also
  left out while "Hide amounts" is on, and what is left of the budget is left out when the
  notification comes in another month than the one it was made in.
- A tap opens the week.

### The budget warning

On the page after an upload, when a budget is set and the orders just added to the running month
took it past a limit: under 80% before and at or over it now, or under 100% before and at or over it
now. So each comes once, without anything having to be remembered. Adding old months never warns.

## Where things live

- `lib/week.ts` the days and facts of a week; `lib/goal.ts` the goal, its periods and its storage;
  `lib/quietWeeks.ts` the periods said to have no orders; `lib/budget.ts` gains `budgetCrossed`.
- `lib/reminder.ts` makes the notifications; `features/account/useReminder.ts` keeps them current.
- `features/week/` the page; `features/insights/GoalCard.tsx`; `features/upload/BudgetWarning.tsx`.
- Goal, quiet periods and "Show amounts" stay on the phone in `phoneStore`, like the budget: never
  sent, kept through a sign-out, deleted with the account.

The privacy notice lists what stays on the phone, so it has to name these three. Its text needs the
owner's word. It changes together with the one for orders by email, so that users are asked once.

## Alternatives left out

- A weekly email from the server: a sender, a new processor and the user's amounts in their mailbox.
- Background work that makes the text when it is due: Android delays or stops it on many phones.
- Counting a goal from the day it was made: half a week always looks like a success.
