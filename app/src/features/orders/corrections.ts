/**
 * Correcting one line of an order: which lines can be corrected, what a change sends, and what it
 * does to the order's total. Pure; amounts are integer paise.
 */
import type { OrderPatch } from './mutations';
import { chargeName, taxName } from './orderText';
import type { OrderDetail } from './queries';

/** The most the API takes for one amount: ₹1 crore (`MAX_AMOUNT_PAISE` in app/db/corrections.py). */
const MAX_AMOUNT = 1_000_000_000;

export type EditableLine = {
  id: string;
  name: string;
  /** Without its sign: a discount of ₹40 is 4000. */
  amount: number;
  sign: 1 | -1;
} & (
  | { type: 'item'; quantity: number; unitPrice: number }
  | { type: 'charge'; quantity: null; unitPrice: null }
);

/** The values on screen; `amount` is null while what is typed is not an amount. */
export type LineDraft = { quantity: number | null; amount: number | null };

/** The lines whose amounts make up the total. A combo's parts have no price of their own. */
export function editableLines({ items, charges }: OrderDetail): EditableLine[] {
  return [
    ...items
      .filter(({ line_kind }) => line_kind !== 'combo_component')
      .map((item): EditableLine => ({
        id: item.id,
        type: 'item',
        name: item.raw_name,
        amount: item.line_total,
        sign: 1,
        quantity: item.quantity,
        unitPrice: item.unit_price,
      })),
    ...charges.map((charge): EditableLine => ({
      id: charge.id,
      type: 'charge',
      // Each tax by its own name: "Taxes" is their sum.
      name: charge.kind === 'tax' ? taxName(charge) : chargeName(charge),
      amount: Math.abs(charge.amount),
      sign: charge.kind === 'discount' || charge.amount < 0 ? -1 : 1,
      quantity: null,
      unitPrice: null,
    })),
  ];
}

const isAllowedAmount = (amount: number): boolean => amount <= MAX_AMOUNT;

/** An amount as it stands in the text field: `98` or `98.50`. */
export function amountText(paise: number): string {
  return paise % 100 === 0 ? String(paise / 100) : (paise / 100).toFixed(2);
}

/** A price times a quantity of up to three decimals, in whole thousandths so no float is used. */
export function priceOf(unitPrice: number, quantity: number): number {
  return Math.round((unitPrice * Math.round(quantity * 1000)) / 1000);
}

/** The change to send, or null when there is none or it is not valid. */
export function correctionOf(line: EditableLine, draft: LineDraft): OrderPatch | null {
  const { amount } = draft;
  if (amount === null || !isAllowedAmount(amount)) return null;
  const amountChanged = amount !== line.amount;
  if (line.type === 'charge') {
    return amountChanged ? { charges: [{ id: line.id, amount: line.sign * amount }] } : null;
  }
  const quantity = draft.quantity ?? line.quantity;
  const quantityChanged = quantity !== line.quantity;
  if (!amountChanged && !quantityChanged) return null;
  return {
    items: [
      {
        id: line.id,
        ...(quantityChanged && { quantity: String(quantity) }),
        ...(amountChanged && { line_total: amount }),
        // A total that is not price times quantity means the price was read wrong too.
        ...(amount !== priceOf(line.unitPrice, quantity) && {
          unit_price: Math.round(amount / quantity),
        }),
      },
    ],
  };
}

/** The order's total once the line has the new amount. */
export function totalAfter(orderTotal: number, line: EditableLine, amount: number): number {
  return orderTotal + line.sign * (amount - line.amount);
}

/** Why the typed amount cannot be saved, or null when it can. */
export function amountProblem(
  orderTotal: number,
  line: EditableLine,
  amount: number | null,
): string | null {
  if (amount === null || !isAllowedAmount(amount)) return 'Type an amount like 98 or 98.50.';
  // The API refuses it too, but cannot say which value is wrong.
  if (totalAfter(orderTotal, line, amount) < 0) return 'The order total can’t go below ₹0.';
  return null;
}
