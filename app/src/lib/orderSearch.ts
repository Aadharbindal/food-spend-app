/** Finding orders on the Orders page: by words, month, city, app and the rest, in the order asked for. Pure. */
import { savedOn } from './discounts';
import { parseInstant } from './format';
import { orderApp, type MadeIn } from './orderApps';
import { needsCheck, pdfKept } from './sourceInvoice';
import { ALL_MONTHS, dishKey, isDishLine, monthOf } from './summary';
import type { ItemRow, OrderRow, Period } from './summary';

export type OrderSort = 'newest' | 'oldest' | 'costliest';

export type OrderFilter = {
  /** Words that must all be in a dish's name or in the restaurant's. */
  text: string;
  period: Period;
  /** The restaurant's; null for all. */
  city: string | null;
  /** The app's name (`orderApp`); null for all. */
  app: string | null;
  /** Only orders something was taken off. */
  discounted: boolean;
  /** Only orders that cost more than this (paise); 0 for all. */
  over: number;
  /** Only orders whose PDF can still be opened at this time (epoch ms); null for all. */
  pdfAt: number | null;
  /** Only orders whose bill the user should look at. */
  toCheck: boolean;
  sort: OrderSort;
};

export type SearchedOrder = OrderRow &
  MadeIn & {
    merchant_name: string | null;
    merchant_city: string | null;
    discount_total: number;
    corrected_at: string | null;
    source_invoices: readonly { status: string; held_until: string | null }[];
  };

/** The dish of an order that a search found, with what it cost in that order. */
export type FoundDish = { name: string; total: number };
export type FoundOrder<Order> = { order: Order; dish: FoundDish | null };

export type OrderSearch<Order> = {
  found: FoundOrder<Order>[];
  /** What the orders found cost altogether. */
  total: number;
  /** What discounts took off them. */
  saved: number;
  /** The dishes the words are in, over the orders with one; null when they name no dish. */
  dishes: { total: number; times: number } | null;
};

export function searchOrders<Order extends SearchedOrder>(
  orders: readonly Order[],
  items: readonly ItemRow[],
  { text, period, city, app, discounted, over, pdfAt, toCheck, sort }: OrderFilter,
): OrderSearch<Order> {
  const words = dishKey(text).split(' ').filter(Boolean);
  const dishes = foundDishes(items, words);
  const found = orders
    .filter(
      (order) =>
        (period === ALL_MONTHS || monthOf(parseInstant(order.ordered_at)) === period) &&
        (city === null || order.merchant_city === city) &&
        (app === null || orderApp(order) === app) &&
        (!discounted || savedOn(order) > 0) &&
        (pdfAt === null || pdfKept(order.source_invoices, new Date(pdfAt))) &&
        (!toCheck || needsCheck(order.source_invoices, order.corrected_at)) &&
        (over === 0 || order.grand_total > over) &&
        (words.length === 0 ||
          dishes.has(order.id) ||
          hasWords(dishKey(order.merchant_name ?? ''), words)),
    )
    .map((order) => ({ order, dish: dishes.get(order.id) ?? null }));
  const ofDishes = found.flatMap(({ dish }) => (dish === null ? [] : [dish.total]));
  return {
    found: sorted(found, sort),
    total: add(found.map(({ order }) => order.grand_total)),
    saved: add(found.map(({ order }) => savedOn(order))),
    dishes: ofDishes.length === 0 ? null : { total: add(ofDishes), times: ofDishes.length },
  };
}

const add = (amounts: readonly number[]): number =>
  amounts.reduce((total, amount) => total + amount, 0);

const hasWords = (name: string, words: readonly string[]): boolean =>
  words.every((word) => name.includes(word));

/** By order: the first dish with all the words, and what every such dish cost together. */
function foundDishes(items: readonly ItemRow[], words: readonly string[]): Map<string, FoundDish> {
  const dishes = new Map<string, FoundDish>();
  if (words.length === 0) return dishes;
  for (const item of items) {
    if (!isDishLine(item) || !hasWords(dishKey(item.raw_name), words)) continue;
    const before = dishes.get(item.order_id);
    dishes.set(item.order_id, {
      name: before?.name ?? item.raw_name,
      total: (before?.total ?? 0) + item.line_total,
    });
  }
  return dishes;
}

/** `found` comes newest first, as the orders do. The costliest is by what the row shows. */
function sorted<Order extends SearchedOrder>(
  found: FoundOrder<Order>[],
  sort: OrderSort,
): FoundOrder<Order>[] {
  if (sort === 'newest') return found;
  if (sort === 'oldest') return [...found].reverse();
  const cost = ({ order, dish }: FoundOrder<Order>) => dish?.total ?? order.grand_total;
  return [...found].sort((a, b) => cost(b) - cost(a));
}
