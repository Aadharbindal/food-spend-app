/**
 * What the calendar on Home says about the days a user orders on. Days and weekdays are those in
 * India, as everywhere (see format.ts); amounts stay integer paise.
 */
import { parseInstant, parseMonth, toIndiaClock } from './format';
import { summaryWindowStart, type OrderRow, type Summary } from './summary';

type DatedOrder = Pick<OrderRow, 'ordered_at'>;

export const WEEKDAYS = [
  'Sunday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
];
/** A heavy day costs more than 3/2 of the usual order day, */
const HEAVY = { of: 3, by: 2 };
/** rounded up to whole tens of rupees (paise), so the screen can name the limit. */
const HEAVY_STEP = 1000;

/**
 * The spending (paise) above which a day is heavy: one and a half times the average day with
 * orders in the summary window. 0 when nothing was spent.
 */
export function heavyDayAbove(
  orders: readonly (DatedOrder & Pick<OrderRow, 'grand_total'>)[],
  now: Date,
): number {
  const windowStart = summaryWindowStart(now).getTime();
  const days = new Set<string>();
  let spent = 0;
  for (const { ordered_at, grand_total } of orders) {
    const orderedAt = parseInstant(ordered_at);
    if (orderedAt < windowStart) continue;
    days.add(toIndiaClock(orderedAt).toISOString().slice(0, 'YYYY-MM-DD'.length));
    spent += grand_total;
  }
  if (spent === 0) return 0;
  return Math.ceil((spent * HEAVY.of) / (HEAVY.by * days.size * HEAVY_STEP)) * HEAVY_STEP;
}

/** The day of a `YYYY-MM` month that cost most, as `Sunday 20`; null when nothing was spent. */
export function heaviestDay(
  heat: Summary['heat'],
  monthKey: string,
): { total: number; name: string } | null {
  const [heaviest] = heat.filter(({ total }) => total > 0).sort((a, b) => b.total - a.total);
  if (heaviest === undefined) return null;
  const { year, month } = parseMonth(monthKey);
  const weekday = new Date(Date.UTC(year, month - 1, heaviest.day)).getUTCDay();
  return { total: heaviest.total, name: `${WEEKDAYS[weekday]} ${heaviest.day}` };
}

export type WeekdayTotal = { times: number; total: number };

/** The orders of each weekday and what they cost, Sunday first as `Date` counts them. */
export function weekdayTotals(
  orders: readonly (DatedOrder & Pick<OrderRow, 'grand_total'>)[],
): WeekdayTotal[] {
  const days = WEEKDAYS.map(() => ({ times: 0, total: 0 }));
  for (const { ordered_at, grand_total } of orders) {
    const day = days[toIndiaClock(parseInstant(ordered_at)).getUTCDay()];
    if (day === undefined) continue;
    day.times += 1;
    day.total += grand_total;
  }
  return days;
}

/** The weekday with the most orders, as `Tuesdays`; null without a clear one (a tie, or once). */
export function busiestWeekday(
  orders: readonly (DatedOrder & Pick<OrderRow, 'grand_total'>)[],
): string | null {
  const counts = weekdayTotals(orders).map(({ times }) => times);
  const most = Math.max(...counts);
  const first = counts.indexOf(most);
  return most > 1 && counts.lastIndexOf(most) === first ? `${WEEKDAYS[first]}s` : null;
}
