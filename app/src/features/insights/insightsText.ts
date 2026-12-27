/** What Insights says about a month and about sizes of orders. Pure. */
import { runChange } from '@/features/orders/homeText';
import { formatMoney, formatMonthLong, formatRupees } from '@/lib/format';
import { spentBy, type FeeBand, type MonthRun } from '@/lib/insights';

/** `By 14 December`; the whole month once it is over. */
export const runUntil = (run: MonthRun, day: number): string =>
  day === run.days
    ? `All of ${formatMonthLong(run.month)}`
    : `By ${day} ${formatMonthLong(run.month)}`;

/** The chart of a month, for screen readers. */
export function describeRun(run: MonthRun): string {
  const day = run.spent.length;
  const parts = [`${runUntil(run, day)}: ${formatMoney(spentBy(run.spent, day))}.`];
  parts.push(`${runChange(run, day).text}.`);
  if (run.heading !== null) {
    parts.push(`Heading for about ${formatRupees(run.heading)}.`);
  }
  return parts.join(' ');
}

export function bandName({ from, to }: FeeBand): string {
  if (from === 0 && to !== null) return `Under ${formatMoney(to)}`;
  return to === null
    ? `${formatMoney(from)} and more`
    : `${formatMoney(from)} to ${formatMoney(to)}`;
}
