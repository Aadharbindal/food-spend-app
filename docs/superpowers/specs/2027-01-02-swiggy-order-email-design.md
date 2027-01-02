# Swiggy orders and the order email: design

Date: 2027-01-02. Asked for by the owner in chat: an order's total is what was paid, and
everything in the app follows from it. Design decisions are delegated.

## 1. What was seen

One Swiggy order (three bills and the "Your Swiggy order was delivered" email) and one Toing email,
all printed to PDF from Gmail. No real value is written here.

- The three bills of the Swiggy order add up to about two and a half times what was paid. The coupon
  and an extra discount are only in the email. So the sum of the bills is not what was paid.
- The email has the restaurant, the order's time (without the year), the dishes, the fees, the
  discounts and "Paid Via <method> ₹<amount>". It can break over two pages anywhere.
- Swiggy's email prints prices with GST in them. Toing's prints "Taxes" as a line.
- Toing's email lists its discount only above the bill ("₹<amount> saved with Promotional Savings").
- The food bill rounds unit prices to the paisa, so 4 x the price can be a paisa off the amount.

## 2. Approaches

1. **The email is the order's summary** (`order_summary`), as Zomato's receipt is. Chosen: one rule
   for "what was paid" on every platform, and the email alone is enough.
2. Add only the email's discount to the bills. Rejected: the bills and the email round and split
   amounts differently, and the email alone would give no order.
3. Let the user type the amount paid. Rejected: work for the user that the email does for them.

## 3. Decisions

1. New parser `app.parsers.swiggy.email` (`swiggy-email-1.0.0`) for both apps; the brand is Toing when the
   email says "Your Toing order". The printed email becomes one page of labelled lines first
   (`email_fields.arrange`), then the usual allow-list redaction runs.
2. The total is the sum of the "Paid Via" lines. The method is not kept, nor are the name, the
   addresses, the email address and the delivery distance.
3. The savings above the bill count only when they explain, to the rupee, what the bill's own lines
   leave open. The rest under a rupee is round-off. Anything more goes to review as "Other amounts",
   and the total stays what was paid.
4. The year is the latest one in which the order is not after the email.
5. The restaurant's city is taken from its address only when the delivery address ends in the same
   one; a shortened address gives none. The food bill then fills it in.
6. An order with its email has no lines from any other bill: the email's replace those of every part,
   and a bill that comes later is attached and adds nothing. Deleting the email rebuilds every part
   from its bill.
7. The food bill and the email agree when their dishes cost the same, or when food, packaging and
   the tax on them together are within a rupee (GST is inside Swiggy's prices).
8. Plain Swiggy's food and fee bills are accepted (`swiggy-invoice-1.1.0`).
9. The app asks for the order email while an order of Swiggy or Toing has only bills.

No migration: every value exists already.

## 4. Not covered

A printed thread with more than one order is refused. Only one email of each app was seen: an unknown
charge is counted and marked for review. An order the user corrected keeps its lines (M2c-1, 7.11).
