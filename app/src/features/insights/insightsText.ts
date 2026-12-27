/** What Insights says about a month and about sizes of orders. Pure. */
import { formatMoney, formatMonthLong, formatRupees } from '@/lib/format';
import { spentBy, type FeeBand, type MonthRun } from '@/lib/insights';
import type { TextTone } from '@/ui/primitives/Text';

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
