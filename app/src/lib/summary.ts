/**
 * The Home numbers, computed in the app from the user's orders and item lines (M3 spec 7.3).
 *
 * Money is integer paise throughout: totals are integer sums, and the only division is the
 * rounded monthly average. Months and days are calendar months and days in Asia/Kolkata, the
 * zone the analytics bucket in (foundation spec, "Times").
 */
import type { Tables } from '@/types/database';

import { fromIndiaClock, toIndiaClock } from './format';

/** The order columns the summary reads. */
export type OrderRow = Pick<Tables<'orders'>, 'id' | 'ordered_at' | 'grand_total' | 'fee_total'>;

/** The item-line columns the summary reads. */
export type ItemRow = Pick<
  Tables<'order_items'>,
  'order_id' | 'raw_name' | 'line_kind' | 'line_total'
>;

export type Summary = {
  /** Spent this month. */
  monthTotal: number;
  lastMonthTotal: number;
  /** (this month - last month) / last month; null when last month is 0. */
  changeRatio: number | null;
  /** The last six months, oldest first, zero-filled; `month` is `YYYY-MM`. */
  months: { month: string; total: number }[];
  /**
   * The monthly average over the six months, counted from the first of them with an order;
   * null when none has one.
   */
  average: number | null;
  /** Fees paid this month. */
  feeTotal: number;
  /** Orders this month. */
  orderCount: number;
  /**
   * The top five dishes by total over the six months (the same window as `months`); `count` is
   * the number of orders with the dish.
   */
  topDishes: { name: string; total: number; count: number }[];
  /** Every day of this month, 1 to its last day, with that day's total. */
  heat: { day: number; total: number }[];
};

const MONTHS_SHOWN = 6;
const TOP_DISHES = 5;

/**
 * Lines the parser leaves out of the items' share of the total: mirrors `UNCOUNTED_LINE_KINDS`
 * in api/src/app/parsers/validation.py. A combo component's price is inside its parent line's,
 * so counting it would count the combo twice.
 */
const UNCOUNTED_LINE_KINDS: ReadonlySet<ItemRow['line_kind']> = new Set(['combo_component']);

/** A calendar day in India: `month` is 0-11, as `Date` counts months. */
type IndiaDay = { year: number; month: number; day: number };

function indiaDay(instant: number): IndiaDay {
  const india = toIndiaClock(instant);
  return { year: india.getUTCFullYear(), month: india.getUTCMonth(), day: india.getUTCDate() };
}

/** `YYYY-MM` for a year and a month that may run outside 0-11 (Date.UTC carries it over). */
function monthKey(year: number, month: number): string {
  const first = new Date(Date.UTC(year, month, 1));
  return `${first.getUTCFullYear()}-${String(first.getUTCMonth() + 1).padStart(2, '0')}`;
}

function daysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
}

/** The oldest of the six months shown, ending with `today`'s month (`month` may run below 0). */
function firstWindowMonth(today: IndiaDay): { year: number; month: number } {
  return { year: today.year, month: today.month - (MONTHS_SHOWN - 1) };
}

/**
 * When the summary window opens: midnight in India on the first day of the oldest of the six
 * months. The dish read filters on it server-side, and `summarise` counts dishes from it.
 */
export function summaryWindowStart(now: Date): Date {
  const first = firstWindowMonth(indiaDay(now.getTime()));
  return fromIndiaClock(Date.UTC(first.year, first.month, 1));
}

/** A plain code-point comparison, so the order never depends on the device's locale. */
function compareText(a: string, b: string): number {
  if (a === b) return 0;
  return a < b ? -1 : 1;
}

/** The dish grouping key: case-folded, whitespace collapsed (normalisation proper is SP3). */
function dishKey(rawName: string): string {
  return collapseWhitespace(rawName).toLowerCase();
}

function collapseWhitespace(text: string): string {
  return text.trim().replace(/\s+/g, ' ');
}

function addTo<K>(totals: Map<K, number>, key: K, amount: number): void {
  totals.set(key, (totals.get(key) ?? 0) + amount);
}

export function summarise(orders: OrderRow[], items: ItemRow[], now: Date): Summary {
  const today = indiaDay(now.getTime());
  const first = firstWindowMonth(today);
  const windowKeys = Array.from({ length: MONTHS_SHOWN }, (_, index) =>
    monthKey(first.year, first.month + index),
  );
  const windowStart = summaryWindowStart(now).getTime();
  const thisMonth = monthKey(today.year, today.month);
  const lastMonth = monthKey(today.year, today.month - 1);

  const monthTotals = new Map<string, number>();
  const monthsWithOrders = new Set<string>();
  const dayTotals = new Map<number, number>();
  const thisMonthOrderIds = new Set<string>();
  const windowOrderIds = new Set<string>();
  let feeTotal = 0;

  for (const order of orders) {
    const orderedAt = Date.parse(order.ordered_at);
    if (orderedAt >= windowStart) windowOrderIds.add(order.id);
    const day = indiaDay(orderedAt);
    const key = monthKey(day.year, day.month);
    addTo(monthTotals, key, order.grand_total);
    monthsWithOrders.add(key);
    if (key === thisMonth) {
      addTo(dayTotals, day.day, order.grand_total);
      thisMonthOrderIds.add(order.id);
      feeTotal += order.fee_total;
    }
  }

  const monthTotal = monthTotals.get(thisMonth) ?? 0;
  const lastMonthTotal = monthTotals.get(lastMonth) ?? 0;
  const months = windowKeys.map((month) => ({ month, total: monthTotals.get(month) ?? 0 }));

  return {
    monthTotal,
    lastMonthTotal,
    changeRatio: lastMonthTotal === 0 ? null : (monthTotal - lastMonthTotal) / lastMonthTotal,
    months,
    average: averageFromFirstOrder(months, monthsWithOrders),
    feeTotal,
    orderCount: thisMonthOrderIds.size,
    topDishes: topDishes(items, windowOrderIds),
    heat: Array.from({ length: daysInMonth(today.year, today.month) }, (_, index) => ({
      day: index + 1,
      total: dayTotals.get(index + 1) ?? 0,
    })),
  };
}

/** The rounded mean of the month totals from the first month with an order; null if none. */
function averageFromFirstOrder(
  months: Summary['months'],
  monthsWithOrders: ReadonlySet<string>,
): number | null {
  const first = months.findIndex(({ month }) => monthsWithOrders.has(month));
  if (first === -1) return null;
  const counted = months.slice(first);
  const sum = counted.reduce((total, { total: monthTotal }) => total + monthTotal, 0);
  return Math.round(sum / counted.length);
}

/**
 * The top dishes among the given orders' item lines, grouped by `dishKey`. A dish shows under its
 * most frequent spelling (whitespace collapsed), a tie going to the first by code point, so the
 * name does not depend on the order the rows arrive in. Ties in total go by name.
 */
function topDishes(items: ItemRow[], orderIds: ReadonlySet<string>): Summary['topDishes'] {
  const dishes = new Map<
    string,
    { spellings: Map<string, number>; total: number; orders: Set<string> }
  >();
  for (const item of items) {
    if (!orderIds.has(item.order_id) || UNCOUNTED_LINE_KINDS.has(item.line_kind)) continue;
    const key = dishKey(item.raw_name);
    const dish = dishes.get(key) ?? { spellings: new Map(), total: 0, orders: new Set<string>() };
    addTo(dish.spellings, collapseWhitespace(item.raw_name), 1);
    dish.total += item.line_total;
    dish.orders.add(item.order_id);
    dishes.set(key, dish);
  }
  return [...dishes.values()]
    .map(({ spellings, total, orders }) => ({
      name: mostFrequent(spellings),
      total,
      count: orders.size,
    }))
    .sort((a, b) => b.total - a.total || compareText(a.name, b.name))
    .slice(0, TOP_DISHES);
}

/** The key seen most often; a tie goes to the first by code point. `counts` is never empty. */
function mostFrequent(counts: ReadonlyMap<string, number>): string {
  const [name] = [...counts].reduce((best, entry) =>
    entry[1] > best[1] || (entry[1] === best[1] && compareText(entry[0], best[0]) < 0)
      ? entry
      : best,
  );
  return name;
}
