/**
 * What the Insights page says beyond the totals: how a month is going, what small orders cost in
 * fees, which dishes are habits, and the records. Pure; integer paise; days are those in India.
 */
import { habitSaving } from './dishStats';
import { parseInstant, parseMonth, toIndiaClock } from './format';
import { recentStart } from './habits';
import { allMonths, dishTotals, monthOf, type ItemRow, type OrderRow } from './summary';

type Spent = Pick<OrderRow, 'ordered_at' | 'grand_total'>;

const DAY_MS = 24 * 60 * 60 * 1000;
/** A month is not worth reckoning ahead in its first days, or from an order or two. */
const HEADING_FROM = { day: 7, orders: 3 };

export type MonthRun = {
  month: string;
  /** The days in it. */
  days: number;
  /** What had been spent by the end of each day, up to today in the running month. */
  spent: number[];
  /** The month before, whole; null before the first order. */
  before: { month: string; spent: number[] } | null;
  /** What it will come to at this pace; null when it is over or cannot be told yet. */
  heading: number | null;
};

const daysIn = (monthName: string): number => {
  const { year, month } = parseMonth(monthName);
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
};

/** What had been spent in the month by the end of each of its first `days` days. */
function runningTotal(orders: readonly Spent[], month: string, days: number): number[] {
  const perDay = Array.from({ length: days }, () => 0);
  for (const { ordered_at, grand_total } of orders) {
    const at = parseInstant(ordered_at);
    if (monthOf(at) !== month) continue;
    const day = toIndiaClock(at).getUTCDate() - 1;
    if (day < days) perDay[day] = (perDay[day] ?? 0) + grand_total;
  }
  let sum = 0;
  return perDay.map((spent) => (sum += spent));
}

/** How a `YYYY-MM` month went day by day, against the one before it. */
export function monthRun(
  orders: readonly (Spent & Pick<OrderRow, 'id' | 'fee_total'>)[],
  now: Date,
  month: string,
): MonthRun {
  const days = daysIn(month);
  const running = month === monthOf(now.getTime());
  const today = running ? toIndiaClock(now.getTime()).getUTCDate() : days;
  const spent = runningTotal(orders, month, today);
  const months = allMonths(orders, now).map((each) => each.month);
  const beforeName = months[months.indexOf(month) + 1];
  const times = orders.filter(({ ordered_at }) => monthOf(parseInstant(ordered_at)) === month);
  const known = today < days && today >= HEADING_FROM.day && times.length >= HEADING_FROM.orders;
  return {
    month,
    days,
    spent,
    before:
      months.includes(month) && beforeName !== undefined
        ? { month: beforeName, spent: runningTotal(orders, beforeName, daysIn(beforeName)) }
        : null,
    heading: known ? Math.round(((spent.at(-1) ?? 0) * days) / today) : null,
  };
}

/** What the month before had cost by this day (from 1); a shorter one by its last. */
export const spentBy = (spent: readonly number[], day: number): number =>
  spent[Math.min(day, spent.length) - 1] ?? 0;

export type FeeBand = {
  /** Orders of `from` up to below `to` (paise); null: no end. */
  from: number;
  to: number | null;
  times: number;
  /** The share of what was paid that went on fees. */
  share: number;
};

const BAND_ENDS = [0, 25000, 50000, null] as const;
/** Fewer orders than this say nothing about their size. */
const BAND_LEAST = 3;

/** How much of an order goes on fees by its size; empty unless two sizes can be compared. */
export function feeBands(
  orders: readonly Pick<OrderRow, 'grand_total' | 'fee_total'>[],
): FeeBand[] {
  const bands = BAND_ENDS.slice(0, -1).flatMap((start, index) => {
    const from = start ?? 0;
    const to = BAND_ENDS[index + 1] ?? null;
    const theirs = orders.filter(
      ({ grand_total }) =>
        grand_total > 0 && grand_total >= from && (to === null || grand_total < to),
    );
    if (theirs.length < BAND_LEAST) return [];
    const paid = theirs.reduce((sum, { grand_total }) => sum + grand_total, 0);
    const fees = theirs.reduce((sum, { fee_total }) => sum + fee_total, 0);
    return [{ from, to, times: theirs.length, share: fees / paid }];
  });
  return bands.length < 2 ? [] : bands;
}

export type DishHabit = { key: string; name: string; times: number; yearlySaving: number };

const HABITS_SHOWN = 3;

/** The dishes the user keeps coming back to, the most spent on first. */
export function dishHabits(
  orders: readonly Pick<OrderRow, 'id' | 'ordered_at'>[],
  items: readonly ItemRow[],
  now: Date,
): DishHabit[] {
  const recent = orders.filter(({ ordered_at }) => parseInstant(ordered_at) >= recentStart(now));
  return dishTotals(items, new Set(recent.map(({ id }) => id)))
    .flatMap(({ key, name, total, count }) => {
      const yearlySaving = habitSaving({ total, times: count });
      return yearlySaving === null || yearlySaving <= 0
        ? []
        : [{ key, name, times: count, yearlySaving }];
    })
    .slice(0, HABITS_SHOWN);
}

export type SavingTip = Pick<DishHabit, 'key' | 'name'> & {
  /** Having it one time less in each of these... */
  less: 'week' | 'month';
  /** ...keeps this much in one of these. */
  saves: number;
  per: 'month' | 'year';
};

/** Of the last 90 days: as many times as there are weeks in them. */
const WEEKLY_FROM = 12;

/** One habit to have a little less of: the one most is spent on; null while there is none. */
export function savingTip(
  orders: readonly Pick<OrderRow, 'id' | 'ordered_at'>[],
  items: readonly ItemRow[],
  now: Date,
): SavingTip | null {
  const [habit] = dishHabits(orders, items, now);
  if (habit === undefined) return null;
  const { key, name, times, yearlySaving } = habit;
  if (times < WEEKLY_FROM) return { key, name, less: 'month', saves: yearlySaving, per: 'year' };
  // One less a month saves a twelfth of that each month, and a month has 52 / 12 weeks.
  return {
    key,
    name,
    less: 'week',
    saves: Math.round((yearlySaving * 52) / (12 * 12)),
    per: 'month',
  };
}

export type Break = {
  /** The days in a row without an order. */
  days: number;
  /** When the orders before and after it were made. */
  after: string;
  until: string;
};

/** The longest time without an order between two orders, the latest of equals; null without one. */
export function longestBreak(orders: readonly Pick<OrderRow, 'ordered_at'>[]): Break | null {
  const made = orders
    .map(({ ordered_at }) => ({
      ordered_at,
      day: Math.floor(toIndiaClock(parseInstant(ordered_at)).getTime() / DAY_MS),
    }))
    .sort((a, b) => a.day - b.day);
  return made.reduce<Break | null>((longest, { ordered_at, day }, index) => {
    const before = made[index - 1];
    const days = before === undefined ? 0 : day - before.day - 1;
    return before === undefined || days < Math.max(1, longest?.days ?? 0)
      ? longest
      : { days, after: before.ordered_at, until: ordered_at };
  }, null);
}

/** The month that cost most, the latest of equals; null while there is only one to go by. */
export function dearestMonth(
  orders: readonly OrderRow[],
  now: Date,
): { month: string; total: number } | null {
  const months = allMonths(orders, now).filter(({ total }) => total > 0);
  if (months.length < 2) return null;
  return months.reduce((most, month) => (month.total > most.total ? month : most));
}

/** The order that cost most; the newest of equals, as they come newest first. */
export function dearestOrder<Order extends Pick<OrderRow, 'grand_total'>>(
  orders: readonly Order[],
): Order | null {
  return orders.reduce<Order | null>(
    (most, order) => (most === null || order.grand_total > most.grand_total ? order : most),
    null,
  );
}
