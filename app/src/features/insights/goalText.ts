import { formatCount, formatMonthLong } from '@/lib/format';
import type { Goal, GoalState } from '@/lib/goal';
import { dateOfDay } from '@/lib/periods';

/** `2 orders a week` */
export const goalText = ({ target, unit }: Pick<Goal, 'target' | 'unit'>): string =>
  target === 0 ? `no orders a ${unit}` : `${formatCount(target, 'order')} a ${unit}`;

/** `1 order so far, 1 left` */
export function runningText({ orders, left }: GoalState['running']): string {
  const so = orders === 0 ? 'No orders so far' : `${formatCount(orders, 'order')} so far`;
  return left < 0 ? `${so}, ${-left} over your goal` : `${so}, ${left} left`;
}

const monthKeyOf = (day: number) => dateOfDay(day).toISOString().slice(0, 'YYYY-MM'.length);

/** `23 Nov` */
export const dayMonth = (day: number): string =>
  `${dateOfDay(day).getUTCDate()} ${formatMonthLong(monthKeyOf(day)).slice(0, 3)}`;

/** `14 to 20 December`, `28 December to 3 January` */
export function spanText(first: number, last: number): string {
  const [from, to] = [first, last].map((day) => ({
    date: dateOfDay(day).getUTCDate(),
    month: formatMonthLong(monthKeyOf(day)),
  })) as [{ date: number; month: string }, { date: number; month: string }];
  const start = from.month === to.month ? `${from.date}` : `${from.date} ${from.month}`;
  return `${start} to ${to.date} ${to.month}`;
}
