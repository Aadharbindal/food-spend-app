/**
 * Invented orders for somebody who has none yet (lib/sampleMode): the same ones every time, as old
 * as they need to be to fill the last six months. They are never written or sent anywhere.
 */
import { fromIndiaClock, toIndiaClock } from '@/lib/format';
import type { ItemRow } from '@/lib/summary';

import type { FeeCharge, OrderDetail, OrderListRow } from './queries';

type Dish = [name: string, price: number];

/** Paise. The places are made up. */
const MENU: { place: string; city: string; dishes: Dish[] }[] = [
  { place: 'Lucknow Handi', city: 'Jaipur', dishes: [['Chicken Biryani', 31900]] },
  {
    place: 'Mishra Tiffins',
    city: 'Jaipur',
    dishes: [
      ['Masala Dosa', 14900],
      ['Filter Coffee', 6900],
    ],
  },
  {
    place: 'Copper Pot Kitchen',
    city: 'Jaipur',
    dishes: [
      ['Butter Chicken', 36900],
      ['Butter Naan', 5900],
    ],
  },
  {
    place: 'Lucknow Handi',
    city: 'Jaipur',
    dishes: [
      ['Chicken Biryani', 31900],
      ['Gulab Jamun', 8900],
    ],
  },
  { place: 'Stone Oven Co.', city: 'Udaipur', dishes: [['Margherita Pizza', 39900]] },
  {
    place: 'Brewline',
    city: 'Jaipur',
    dishes: [
      ['Cold Coffee', 18900],
      ['Veg Sandwich', 16900],
    ],
  },
  { place: 'Himalaya Momos', city: 'Udaipur', dishes: [['Chicken Momos', 17900]] },
];

const ORDERS = 64;
const DAYS_APART = 2.8;
/** The hours in India they were placed at. */
const HOURS = [20, 13, 21];

/** What a sample account has set as its budget. */
export const SAMPLE_BUDGET = 600000;

const uuid = (kind: number, order: number, line = 0): string =>
  `${String(kind).padStart(8, '0')}-0000-4000-8000-${String(order * 100 + line).padStart(12, '0')}`;

const sum = (amounts: number[]): number => amounts.reduce((total, amount) => total + amount, 0);

/** Placed `days` before today, always in the past. */
function placedAt(now: Date, days: number, hour: number): string {
  const today = toIndiaClock(now.getTime());
  const wallClock = Date.UTC(
    today.getUTCFullYear(),
    today.getUTCMonth(),
    today.getUTCDate() - days,
    hour,
    12,
  );
  return fromIndiaClock(wallClock).toISOString();
}

function sampleOrder(index: number, now: Date): OrderDetail {
  const { place, city, dishes } = MENU[index % MENU.length] ?? { place: '', city: '', dishes: [] };
  const id = uuid(1, index);
  const source_invoice_id = uuid(2, index);
  const ordered_at = placedAt(now, 1 + Math.floor(index * DAYS_APART), HOURS[index % 3] ?? 20);
  const items = dishes.map(([raw_name, price], line) => ({
    id: uuid(3, index, line),
    line_no: line + 1,
    line_kind: 'item' as const,
    parent_item_id: null,
    raw_name,
    variant_raw: null,
    quantity: 1,
    quantity_unit: null,
    unit_price: price,
    line_total: price,
    source_invoice_id,
  }));
  const item_total = sum(items.map(({ line_total }) => line_total));
  const tax = Math.round(item_total * 0.025);
  const discount = index % 3 === 0 ? -4000 : 0;
  const bill = [
    ['delivery', 'Delivery charge', 1900 + (index % 4) * 800],
    ['platform', 'Platform fee', 1000],
    ['packaging', 'Restaurant packaging charge', 1500],
    ['tax', 'CGST', tax],
    ['tax', 'SGST', tax],
    ['discount', 'Discount', discount],
  ] as const;
  const charges = bill
    .filter(([, , amount]) => amount !== 0)
    .map(([kind, label_raw, amount], line) => ({
      id: uuid(4, index, line),
      kind,
      label_raw,
      amount,
      discount_funder: kind === 'discount' ? ('unknown' as const) : null,
      tax_component:
        kind !== 'tax' ? null : label_raw === 'CGST' ? ('cgst' as const) : ('sgst' as const),
      taxed_charge_kind: null,
      source_invoice_id,
    }));
  const fee_total = sum(charges.filter(isFee).map(({ amount }) => amount));
  return {
    order: {
      id,
      // Some from another app, so that there are two to choose from.
      ...(index % 4 === 3
        ? ({ platform: 'swiggy', brand: 'toing' } as const)
        : ({ platform: 'zomato', brand: null } as const)),
      completeness: 'complete',
      merchant_name: place,
      merchant_name_raw: place,
      merchant_city: city,
      ordered_at,
      ordered_at_precision: 'minute',
      item_total,
      fee_total,
      tax_total: tax * 2,
      discount_total: discount,
      grand_total: item_total + fee_total + tax * 2 + discount,
      corrected_at: null,
    },
    items,
    charges,
    invoices: [],
  };
}

const isFee = ({ kind }: { kind: FeeCharge['kind'] }) => kind !== 'tax' && kind !== 'discount';

/** Every sample order, the newest first. */
const all = (now: Date): OrderDetail[] =>
  Array.from({ length: ORDERS }, (_, index) => sampleOrder(index, now));

/** What each read of the user's orders (queries.ts) gives instead. */
export const sampleReads = {
  orders: (now: Date): OrderListRow[] =>
    all(now).map(({ order, items }) => ({
      id: order.id,
      platform: order.platform,
      brand: order.brand,
      completeness: order.completeness,
      merchant_name: order.merchant_name,
      ordered_at: order.ordered_at,
      ordered_at_precision: order.ordered_at_precision,
      grand_total: order.grand_total,
      fee_total: order.fee_total,
      discount_total: order.discount_total,
      merchant_city: order.merchant_city,
      corrected_at: null,
      first_item: items[0]?.raw_name ?? null,
      source_invoices: [],
    })),
  order: (id: string, now: Date): OrderDetail | null =>
    all(now).find(({ order }) => order.id === id) ?? null,
  dishItems: (now: Date): ItemRow[] =>
    all(now).flatMap(({ order, items }) =>
      items.map(({ raw_name, variant_raw, line_kind, line_total, unit_price }) => ({
        order_id: order.id,
        raw_name,
        variant_raw,
        line_kind,
        line_total,
        unit_price,
      })),
    ),
  feeCharges: (now: Date): FeeCharge[] =>
    all(now).flatMap(({ order, charges }) =>
      charges.filter(isFee).map(({ kind, label_raw, amount }) => ({
        order_id: order.id,
        kind,
        label_raw,
        amount,
      })),
    ),
};
