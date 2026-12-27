/** What Home says about its months, its greeting, and the rows of the order list. Pure. */
import { formatMoney, formatMonthLong, parseInstant, toIndiaClock } from '@/lib/format';
import { monthRun, spentBy, type MonthRun } from '@/lib/insights';
import type { FoundOrder } from '@/lib/orderSearch';
import { ALL_MONTHS, allMonths, monthOf, type Period } from '@/lib/summary';
import type { TextTone } from '@/ui/primitives/Text';

import type { OrderListRow } from './queries';

/** By the clock in India: the evening lasts until the morning begins at 5. */
export function greeting(now: number): string {
  const hour = toIndiaClock(now).getUTCHours();
  if (hour >= 5 && hour < 12) return 'Good morning';
  if (hour >= 12 && hour < 17) return 'Good afternoon';
  return 'Good evening';
}

export const periodName = (period: Period): string =>
  period === ALL_MONTHS ? 'All months' : formatMonthLong(period);

const withYear = (month: string): string =>
  `${formatMonthLong(month)} ${month.slice(0, 'YYYY'.length)}`;

/** A month's sum up to a day (from 1), against the month before at the same point. */
export function runChange(run: MonthRun, day: number): { text: string; tone: TextTone } {
  if (run.before === null) return { text: 'Your first month with orders', tone: 'muted' };
  const over = day === run.days;
  const then = over ? (run.before.spent.at(-1) ?? 0) : spentBy(run.before.spent, day);
  const change = spentBy(run.spent, day) - then;
  const month = formatMonthLong(run.before.month);
  const name = over ? month : `at this point in ${month}`;
  if (change === 0) return { text: `The same as ${name}`, tone: 'muted' };
  const amount = formatMoney(Math.abs(change));
  return change > 0
    ? { text: `${amount} more than ${name}`, tone: 'red' }
    : { text: `${amount} less than ${name}`, tone: 'emerald' };
}

/** How a period went, against the month before: the running month only up to today. */
export function monthChange(
  orders: readonly OrderListRow[],
  now: Date,
  period: Period,
): { text: string; tone: TextTone } {
  const months = allMonths(orders, now).map(({ month }) => month);
  if (period === ALL_MONTHS) {
    const oldest = months.at(-1);
    return { text: oldest ? `Since ${withYear(oldest)}` : '', tone: 'muted' };
  }
  if (!months.includes(period)) return { text: 'Before your first order', tone: 'muted' };
  const run = monthRun(orders, now, period);
  return runChange(run, run.spent.length);
}

export type ListRow =
  | { type: 'month'; key: string; title: string }
  | ({ type: 'order'; key: string } & FoundOrder<OrderListRow>);

/** The orders as they come; by date, under a heading for each month in India. */
export function listRows(
  found: readonly FoundOrder<OrderListRow>[],
  { byMonth }: { byMonth: boolean },
): ListRow[] {
  const rows: ListRow[] = [];
  let current = '';
  for (const each of found) {
    const month = monthOf(parseInstant(each.order.ordered_at));
    if (byMonth && month !== current) {
      current = month;
      rows.push({ type: 'month', key: month, title: withYear(month) });
    }
    rows.push({ type: 'order', key: each.order.id, ...each });
  }
  return rows;
}
