/** What Home says about its months, its greeting, and the rows of the order list. Pure. */
import { formatMoney, formatMonthLong, parseInstant, toIndiaClock } from '@/lib/format';
import type { FoundOrder } from '@/lib/orderSearch';
import { ALL_MONTHS, monthOf, type Period, type Summary } from '@/lib/summary';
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

/**
 * How a month compares with the one before it: more is red, less is emerald. `all` is every month
 * since the first order, the newest first (`allMonths`).
 */
export function monthChange(
  all: Summary['months'],
  period: Period,
): { text: string; tone: TextTone } {
  const oldest = all.at(-1);
  if (period === ALL_MONTHS) {
    return { text: oldest ? `Since ${withYear(oldest.month)}` : '', tone: 'muted' };
  }
  const index = all.findIndex(({ month }) => month === period);
  const month = all[index];
  if (month === undefined) return { text: 'Before your first order', tone: 'muted' };
  const before = all[index + 1];
  if (before === undefined) return { text: 'First month with orders', tone: 'muted' };
  const change = month.total - before.total;
  const name = formatMonthLong(before.month);
  if (change === 0) return { text: `Same as ${name}`, tone: 'muted' };
  const amount = formatMoney(Math.abs(change));
  if (change > 0) return { text: `${amount} more than ${name}`, tone: 'red' };
  // The running month is not over yet, so it has not been saved for good.
  return { text: `${amount} less than ${name}${index === 0 ? ' so far' : ''}`, tone: 'emerald' };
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
