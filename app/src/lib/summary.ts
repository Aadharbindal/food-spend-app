/**
 * The Home numbers, computed in the app from the user's orders and item lines (M3 spec 7.3).
 *
 * Money is integer paise throughout: totals are integer sums, and the only division is the
 * rounded monthly average. Months and days are calendar months and days in Asia/Kolkata, the
 * zone the analytics bucket in (foundation spec, "Times").
 */
import type { Tables } from '@/types/database';

import { fromIndiaClock, parseInstant, parseMonth, toIndiaClock } from './format';

/** The order columns the summary reads. */
export type OrderRow = Pick<Tables<'orders'>, 'id' | 'ordered_at' | 'grand_total' | 'fee_total'>;

/** The item-line columns the summary reads. */
export type ItemRow = Pick<
  Tables<'order_items'>,
  'order_id' | 'raw_name' | 'variant_raw' | 'line_kind' | 'line_total' | 'unit_price'
>;

/** Every month since the first order, as one. */
export const ALL_MONTHS = 'all';
/** What Home and Orders can be about: one month, as `YYYY-MM`, or `ALL_MONTHS`. */
export type Period = string;

export type DishTotal = {
  /** What groups its spellings (`dishKey`). */
  key: string;
  name: string;
  total: number;
  /** The number of orders with the dish. */
  count: number;
};

export type Summary = {
  /** Spent in the period. */
  total: number;
  /**
   * Six months, oldest first, zero-filled; `month` is `YYYY-MM`. They end with the running month,
   * or six, twelve, ... months earlier when the period is older: picking one of them moves none.
   */
  months: { month: string; total: number }[];
  /**
   * The monthly average over the six months, counted from the first of them with an order;
   * null when none has one.
   */
  average: number | null;
  /** Fees paid in the period. */
  feeTotal: number;
  /** Orders in the period. */
  orderCount: number;
  /** The top five dishes of the period by total. */
  topDishes: DishTotal[];
  /** Every day of the period's month, 1 to its last day, with that day's total; empty for all. */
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

/** The month in India of an instant, as `YYYY-MM`. */
export function monthOf(instant: number): string {
  const { year, month } = indiaDay(instant);
  return monthKey(year, month);
}

/** The oldest of the six months shown, ending with `today`'s month (`month` may run below 0). */
function firstWindowMonth(today: IndiaDay): { year: number; month: number } {
  return { year: today.year, month: today.month - (MONTHS_SHOWN - 1) };
}

/**
 * When the summary window opens: midnight in India on the first day of the oldest of the six
 * months.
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

/** What an item line counts for in the money spent on dishes. */
export const isDishLine = ({ line_kind }: Pick<ItemRow, 'line_kind'>): boolean =>
  !UNCOUNTED_LINE_KINDS.has(line_kind);

/** The dish grouping key: case-folded, whitespace collapsed (normalisation proper is SP3). */
export function dishKey(rawName: string): string {
  return collapseWhitespace(rawName).toLowerCase();
}

function collapseWhitespace(text: string): string {
  return text.trim().replace(/\s+/g, ' ');
}

function addTo<K>(totals: Map<K, number>, key: K, amount: number): void {
  totals.set(key, (totals.get(key) ?? 0) + amount);
}

/** The numbers of a period (this month unless said otherwise) as of `now`. */
export function summarise(
  orders: readonly OrderRow[],
  items: readonly ItemRow[],
  now: Date,
  period: Period = monthOf(now.getTime()),
): Summary {
  const monthTotals = new Map<string, number>();
  const dayTotals = new Map<number, number>();
  const orderIds = new Set<string>();
  let total = 0;
  let feeTotal = 0;

  for (const order of orders) {
    const day = indiaDay(parseInstant(order.ordered_at));
    const key = monthKey(day.year, day.month);
    addTo(monthTotals, key, order.grand_total);
    if (period !== ALL_MONTHS && key !== period) continue;
    addTo(dayTotals, day.day, order.grand_total);
    orderIds.add(order.id);
    total += order.grand_total;
    feeTotal += order.fee_total;
  }

  const months = shownMonths(now, period).map((month) => ({
    month,
    total: monthTotals.get(month) ?? 0,
  }));
  return {
    total,
    months,
    average: averageFromFirstOrder(months, monthTotals),
    feeTotal,
    orderCount: orderIds.size,
    topDishes: dishTotals(items, orderIds).slice(0, TOP_DISHES),
    heat: period === ALL_MONTHS ? [] : heatOf(period, dayTotals),
  };
}

/** The six months up to now, or the earlier six that the period is one of. */
function shownMonths(now: Date, period: Period): string[] {
  const running = indiaDay(now.getTime());
  const shown = period === ALL_MONTHS ? null : parseMonth(period);
  const ago = shown ? (running.year - shown.year) * 12 + running.month - (shown.month - 1) : 0;
  const last = running.month - Math.floor(ago / MONTHS_SHOWN) * MONTHS_SHOWN;
  return Array.from({ length: MONTHS_SHOWN }, (_, index) =>
    monthKey(running.year, last - (MONTHS_SHOWN - 1) + index),
  );
}

function heatOf(monthName: string, dayTotals: ReadonlyMap<number, number>): Summary['heat'] {
  const { year, month } = parseMonth(monthName);
  return Array.from({ length: daysInMonth(year, month - 1) }, (_, index) => ({
    day: index + 1,
    total: dayTotals.get(index + 1) ?? 0,
  }));
}

/** Every month from the first order to now with its total, the newest first. */
export function allMonths(orders: readonly OrderRow[], now: Date): Summary['months'] {
  const totals = new Map<string, number>();
  let oldest = now.getTime();
  for (const { ordered_at, grand_total } of orders) {
    const orderedAt = parseInstant(ordered_at);
    addTo(totals, monthOf(orderedAt), grand_total);
    oldest = Math.min(oldest, orderedAt);
  }
  const running = indiaDay(now.getTime());
  const first = indiaDay(oldest);
  const count = (running.year - first.year) * 12 + running.month - first.month + 1;
  return Array.from({ length: count }, (_, index) => {
    const month = monthKey(running.year, running.month - index);
    return { month, total: totals.get(month) ?? 0 };
  });
}

/** The rounded mean of the month totals from the first month with an order; null if none. */
function averageFromFirstOrder(
  months: Summary['months'],
  monthsWithOrders: ReadonlyMap<string, number>,
): number | null {
  const first = months.findIndex(({ month }) => monthsWithOrders.has(month));
  if (first === -1) return null;
  const counted = months.slice(first);
  const sum = counted.reduce((total, { total: monthTotal }) => total + monthTotal, 0);
  return Math.round(sum / counted.length);
}

/**
 * The dishes among the given orders' item lines, grouped by `dishKey`. A dish shows under its
 * most frequent spelling (whitespace collapsed), a tie going to the first by code point, so the
 * name does not depend on the order the rows arrive in. The costliest first; ties in total go by name.
 */
export function dishTotals(items: readonly ItemRow[], orderIds: ReadonlySet<string>): DishTotal[] {
  const dishes = new Map<
    string,
    { spellings: Map<string, number>; total: number; orders: Set<string> }
  >();
  for (const item of items) {
    if (!orderIds.has(item.order_id) || !isDishLine(item)) continue;
    const key = dishKey(item.raw_name);
    const dish = dishes.get(key) ?? { spellings: new Map(), total: 0, orders: new Set<string>() };
    addTo(dish.spellings, collapseWhitespace(item.raw_name), 1);
    dish.total += item.line_total;
    dish.orders.add(item.order_id);
    dishes.set(key, dish);
  }
  return [...dishes]
    .map(([key, { spellings, total, orders }]) => ({
      key,
      name: mostFrequent(spellings),
      total,
      count: orders.size,
    }))
    .sort((a, b) => b.total - a.total || compareText(a.name, b.name));
}

/** The spelling a dish shows under: its most frequent one. `names` is never empty. */
export function dishName(names: readonly string[]): string {
  const spellings = new Map<string, number>();
  for (const name of names) addTo(spellings, collapseWhitespace(name), 1);
  return mostFrequent(spellings);
}

/** The key seen most often; a tie goes to the first by code point. `counts` is never empty. */
export function mostFrequent(counts: ReadonlyMap<string, number>): string {
  const [name] = [...counts].reduce((best, entry) =>
    entry[1] > best[1] || (entry[1] === best[1] && compareText(entry[0], best[0]) < 0)
      ? entry
      : best,
  );
  return name;
}
