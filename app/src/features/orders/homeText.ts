/** What Home says about its months, and the rows of its list. Pure. */
import { formatMoney, formatMonthLong, parseInstant, toIndiaClock } from '@/lib/format';
import type { Summary } from '@/lib/summary';
import type { TextTone } from '@/ui/primitives/Text';

import type { OrderListRow } from './queries';

type Months = Summary['months'];

/** The month in India of an order, as `YYYY-MM`. */
const monthOf = ({ ordered_at }: Pick<OrderListRow, 'ordered_at'>): string =>
  toIndiaClock(parseInstant(ordered_at)).toISOString().slice(0, 'YYYY-MM'.length);

/** The month of the oldest order, which may be long before the months shown. */
export function firstMonth(orders: readonly OrderListRow[]): string | null {
  const oldest = orders.at(-1); // Newest first, as they come.
  return oldest === undefined ? null : monthOf(oldest);
}

/**
 * How a month compares with the one before it: more is red, less is emerald. `first` is the
 * `firstMonth` of all orders: there is nothing before it to compare with.
 */
export function monthChange(
  months: Months,
  index: number,
  first: string | null,
): { text: string; tone: TextTone } {
  if (first !== null && months[index]?.month === first) {
    return { text: 'First month with orders', tone: 'muted' };
  }
  const before = months[index - 1];
  if (before === undefined) return { text: 'Oldest month shown', tone: 'muted' };
  const change = (months[index]?.total ?? 0) - before.total;
  const name = formatMonthLong(before.month);
  if (change === 0) return { text: `Same as ${name}`, tone: 'muted' };
  const amount = formatMoney(Math.abs(change));
  if (change > 0) return { text: `${amount} more than ${name}`, tone: 'red' };
  // The running month is not over yet, so it has not been saved for good.
  const soFar = index === months.length - 1 ? ' so far' : '';
  return { text: `${amount} less than ${name}${soFar}`, tone: 'emerald' };
}

export type HomeRow =
  | { type: 'month'; key: string; title: string }
  | { type: 'order'; key: string; order: OrderListRow };

/** The orders, newest first as they come, under a heading for each month in India. */
export function homeRows(orders: readonly OrderListRow[]): HomeRow[] {
  const rows: HomeRow[] = [];
  let current = '';
  for (const order of orders) {
    const month = monthOf(order);
    if (month !== current) {
      current = month;
      const title = `${formatMonthLong(month)} ${month.slice(0, 'YYYY'.length)}`;
      rows.push({ type: 'month', key: month, title });
    }
    rows.push({ type: 'order', key: order.id, order });
  }
  return rows;
}
