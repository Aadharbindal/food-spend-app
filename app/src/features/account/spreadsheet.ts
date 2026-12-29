/** Every order as one sheet that Excel and Google Sheets open: CSV, a line for each part of a bill. */
import { chargeName, restaurantName, taxName } from '@/features/orders/orderText';
import type { OrderListRow } from '@/features/orders/queries';
import { parseInstant, toIndiaClock } from '@/lib/format';
import { orderApp } from '@/lib/orderApps';
import { isDishLine } from '@/lib/summary';
import type { Tables } from '@/types/database';

type SheetOrder = Pick<
  OrderListRow,
  | 'id'
  | 'platform'
  | 'brand'
  | 'merchant_name'
  | 'merchant_city'
  | 'ordered_at'
  | 'ordered_at_precision'
  | 'grand_total'
>;
export type SheetItem = Pick<
  Tables<'order_items'>,
  | 'order_id'
  | 'raw_name'
  | 'variant_raw'
  | 'line_kind'
  | 'quantity'
  | 'quantity_unit'
  | 'line_total'
>;
export type SheetCharge = Pick<
  Tables<'order_charges'>,
  'order_id' | 'kind' | 'label_raw' | 'amount' | 'tax_component' | 'taxed_charge_kind'
>;

/** Excel takes a file without it for one in the phone's old encoding, and breaks names in Hindi. */
const UTF8_MARK = '\uFEFF';
const LINE_END = '\r\n';
const HEADING = [
  'Date',
  'Time',
  'App',
  'Restaurant',
  'City',
  'Type',
  'Name',
  'Quantity',
  'Amount (INR)',
];

type Line = { type: string; name: string; quantity: string; amount: number };

/**
 * The orders as they come. The lines of an order add up to what it cost: where the invoice's own
 * lines do not, one more says by how much.
 */
export function ordersSheet(
  orders: readonly SheetOrder[],
  items: readonly SheetItem[],
  charges: readonly SheetCharge[],
): string {
  const itemsOf = byOrder(items);
  const chargesOf = byOrder(charges);
  const rows = orders.flatMap((order) => {
    const start = [...clock(order), orderApp(order)];
    const place = [restaurantName(order.merchant_name), order.merchant_city ?? ''].map(text);
    return linesOf(order, itemsOf.get(order.id) ?? [], chargesOf.get(order.id) ?? []).map((line) =>
      [...start, ...place, line.type, text(line.name), line.quantity, rupees(line.amount)].map(
        cell,
      ),
    );
  });
  return UTF8_MARK + [HEADING, ...rows].map((row) => row.join(',') + LINE_END).join('');
}

function linesOf(
  { grand_total }: SheetOrder,
  items: readonly SheetItem[],
  charges: readonly SheetCharge[],
): Line[] {
  const lines = [
    // What is in a combo costs nothing of its own.
    ...items.filter(isDishLine).map((item) => ({
      type: 'Dish',
      name: item.variant_raw === null ? item.raw_name : `${item.raw_name} (${item.variant_raw})`,
      quantity: [item.quantity, item.quantity_unit].filter((part) => part !== null).join(' '),
      amount: item.line_total,
    })),
    ...charges.map((charge) => ({
      type: CHARGE_TYPES[charge.kind] ?? 'Fee',
      name: charge.kind === 'tax' ? taxName(charge) : chargeName(charge),
      quantity: '',
      amount: charge.amount,
    })),
  ];
  const missing = grand_total - lines.reduce((sum, { amount }) => sum + amount, 0);
  if (missing === 0) return lines;
  const name = 'Not explained by the invoice';
  return [...lines, { type: 'Difference', name, quantity: '', amount: missing }];
}

const CHARGE_TYPES: { [kind: string]: string | undefined } = {
  tax: 'Tax',
  discount: 'Discount',
  round_off: 'Rounding',
};

function byOrder<Row extends { order_id: string }>(rows: readonly Row[]): Map<string, Row[]> {
  const groups = new Map<string, Row[]>();
  for (const row of rows) {
    const group = groups.get(row.order_id);
    if (group === undefined) groups.set(row.order_id, [row]);
    else group.push(row);
  }
  return groups;
}

/** Date and time in India, in the one form that every spreadsheet reads the same way. */
function clock({ ordered_at, ordered_at_precision }: SheetOrder): [date: string, time: string] {
  const iso = toIndiaClock(parseInstant(ordered_at)).toISOString();
  return [iso.slice(0, 10), ordered_at_precision === 'minute' ? iso.slice(11, 16) : ''];
}

/** A plain number, in rupees, that a spreadsheet can add up. */
function rupees(paise: number): string {
  const digits = String(Math.abs(paise)).padStart(3, '0');
  return `${paise < 0 ? '-' : ''}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

/** Text from an invoice: a spreadsheet would run what starts like a formula. */
const text = (value: string): string => (/^[=+\-@\t\r]/.test(value) ? `'${value}` : value);

const cell = (value: string): string =>
  /[",\r\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
