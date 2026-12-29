/** What the order screens call things, in one place. */
import { savedOn } from '@/lib/discounts';
import { dishCategory, type DishCategory } from '@/lib/dishes';
import { formatCount, formatDate, formatMoney } from '@/lib/format';
import { daysLeft } from '@/lib/sourceInvoice';

import type { InvoiceState, OrderDetail, OrderListRow } from './queries';

type Item = OrderDetail['items'][number];
type Charge = OrderDetail['charges'][number];
type ReviewReason = InvoiceState['review_reasons'][number];

/**
 * What each value of a database type is called. The type makes sure none we know is missing. The
 * server may know newer ones than this version of the app, so a lookup can find nothing.
 */
type Names<Known extends string> = Readonly<Record<Known, string>> & {
  readonly [newer: string]: string | undefined;
};

export const restaurantName = (name: string | null): string => name ?? 'Unknown place';

/** The photo that stands for an order: its first dish's, on the list and on its own page alike. */
export function orderPhoto(firstItem: string | null): DishCategory | null {
  return firstItem === null ? null : dishCategory(firstItem);
}

const CHARGE_NAMES: Names<Exclude<Charge['kind'], 'other'>> = {
  delivery: 'Delivery fee',
  platform: 'Platform fee',
  quick_mode: 'Quick mode fee',
  payment_fee: 'Payment fee',
  packaging: 'Packaging',
  small_cart: 'Small cart fee',
  surge: 'Surge fee',
  tip: 'Tip',
  donation: 'Donation',
  discount: 'Discount',
  tax: 'Taxes',
  round_off: 'Round-off',
};

const TAX_NAMES: Names<NonNullable<Charge['tax_component']>> = {
  cgst: 'Central tax (CGST)',
  sgst: 'State tax (SGST)',
  igst: 'Integrated tax (IGST)',
  cess: 'Extra tax (cess)',
};

/** A tax by itself, with its printed short name to find it on the invoice, and what it is on. */
export function taxName({
  tax_component,
  taxed_charge_kind,
}: {
  tax_component: string | null;
  taxed_charge_kind: string | null;
}): string {
  if (tax_component === null && taxed_charge_kind === null) return 'Taxes';
  const tax = TAX_NAMES[tax_component ?? ''] ?? 'Tax';
  if (taxed_charge_kind === null) return `${tax} on food`;
  return `${tax} on ${CHARGE_NAMES[taxed_charge_kind]?.toLowerCase() ?? 'another charge'}`;
}

/** A charge we do not know keeps the name printed on the invoice. */
export function chargeName({ kind, label_raw }: { kind: string; label_raw: string }): string {
  return CHARGE_NAMES[kind] ?? label_raw;
}

/** `Half`, `×2` or `Half · ×2 kg`: what there is to say about a dish next to its name. */
export function itemNote({
  variant_raw,
  quantity,
  quantity_unit,
}: Pick<Item, 'variant_raw' | 'quantity' | 'quantity_unit'>): string {
  const unit = quantity_unit === null ? '' : ` ${quantity_unit}`;
  const count = quantity === 1 && unit === '' ? null : `×${quantity}${unit}`;
  return [variant_raw, count].filter(Boolean).join(' · ');
}

export type BillTone = 'plain' | 'quiet' | 'fee' | 'saving';
export type BillLine = { key: string; name: string; amount: number; tone: BillTone };

/** The bill line by line; the taxes are one line, as nobody checks CGST and SGST apart. */
export function billLines({ items, charges, order }: OrderDetail): BillLine[] {
  return [
    ...items
      .filter(({ line_kind }) => line_kind !== 'combo_component')
      .map(({ id, raw_name, quantity, line_total }): BillLine => ({
        key: id,
        name: quantity === 1 ? raw_name : `${raw_name} ×${quantity}`,
        amount: line_total,
        tone: 'plain',
      })),
    ...charges
      .filter(({ kind }) => kind !== 'tax' && kind !== 'discount')
      .map((charge): BillLine => ({
        key: charge.id,
        name: chargeName(charge),
        amount: charge.amount,
        tone: charge.kind === 'round_off' ? 'quiet' : 'fee',
      })),
    ...(order.tax_total === 0
      ? []
      : [{ key: 'tax', name: 'Taxes', amount: order.tax_total, tone: 'quiet' } as const]),
    ...(order.discount_total === 0
      ? []
      : [
          {
            key: 'discount',
            name: 'Discount',
            amount: order.discount_total,
            tone: 'saving',
          } as const,
        ]),
  ];
}

const REVIEW_COPY: Record<ReviewReason, string> = {
  arithmetic_mismatch: 'The items and charges don’t add up to the total on the invoice.',
  unknown_charge_label: 'The total includes a charge we don’t recognise.',
  missing_field: 'Some details were missing on the invoice.',
  new_fingerprint: 'This invoice looks new to us, so check the numbers.',
  conflicting_invoice: 'Two copies of this order disagree.',
};
/** The reason that asks most of the user comes first; one is enough to say. */
const BY_WEIGHT: readonly ReviewReason[] = [
  'arithmetic_mismatch',
  'conflicting_invoice',
  'unknown_charge_label',
  'missing_field',
  'new_fingerprint',
];

/** Why the source invoice needs a look. */
export function reviewText(reasons: readonly ReviewReason[]): string {
  const reason = BY_WEIGHT.find((each) => reasons.includes(each));
  return reason === undefined ? 'Check the numbers on this bill.' : REVIEW_COPY[reason];
}

export function daysLeftText(days: number): string {
  return `${formatCount(days, 'day')} left`;
}

const COPY_STATUS: Names<InvoiceState['status']> = {
  parsed: 'Read',
  needs_review: 'Needs review',
  processing: 'Being read',
  failed: 'Couldn’t be read',
};

/** One of the order's other invoices: `Needs review · 26 days left`. */
export function copyStatus(invoice: InvoiceState, now: Date): string {
  return `${COPY_STATUS[invoice.status] ?? 'Saved'} · ${pdfText(invoice, now)}`;
}

const BILL_NAMES: Names<NonNullable<InvoiceState['doc_kind']>> = {
  merchant_tax_invoice: 'Food bill',
  combined: 'Food bill',
  unknown: 'Bill',
  platform_fee_invoice: 'Fee bill',
  delivery_fee_invoice: 'Delivery bill',
  fee_invoice: 'Fee bill',
  order_summary: 'Order summary',
};

/** What one of an order's bills is for. */
export const billName = ({ doc_kind }: Pick<InvoiceState, 'doc_kind'>): string =>
  (doc_kind === null ? undefined : BILL_NAMES[doc_kind]) ?? 'Bill';

/**
 * What is not in the total, as far as the bills that came by themselves tell; null when nothing
 * seems to be. Each of Zomato's PDFs is about the whole order, but one without the food needs the
 * order's summary.
 */
export function missingBill({
  platform,
  completeness,
}: Pick<OrderListRow, 'platform' | 'completeness'>): { title: string; body: string } | null {
  if (completeness === 'fees_only') {
    return {
      title: 'The food bill is missing',
      body:
        platform === 'zomato'
          ? 'This invoice has only the fees. Add the order summary PDF of this order to see the dishes and the full total.'
          : 'Only fees are counted so far. Add the food bill of this order to see the dishes and the full total.',
    };
  }
  if (completeness === 'merchant_only' && platform !== 'zomato') {
    return {
      title: 'No delivery bill yet',
      body: 'If this order came with a separate delivery bill, add it too. The total then goes up by itself.',
    };
  }
  return null;
}

/** How long the PDF can still be opened: `26 days left`. */
export function pdfText(
  { held_until, pinned_for_feedback }: Pick<InvoiceState, 'held_until' | 'pinned_for_feedback'>,
  now: Date,
): string {
  if (held_until === null) return 'PDF deleted';
  return pinned_for_feedback ? 'Kept for your report' : daysLeftText(daysLeft(held_until, now));
}

/** `₹31 fees`, or nothing without fees. */
export function feesText(feeTotal: number): string | null {
  return feeTotal > 0 ? `${formatMoney(feeTotal)} fees` : null;
}

/** `₹120 saved`, or nothing without a discount. */
export function savedText(order: Pick<OrderListRow, 'discount_total'>): string | null {
  const saved = savedOn(order);
  return saved > 0 ? `${formatMoney(saved)} saved` : null;
}

export function dateOf(iso: string): string {
  return formatDate(iso, 'date', 'with-year');
}
