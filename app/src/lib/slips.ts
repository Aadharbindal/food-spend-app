/**
 * What the slip over the plate on Home says: one short fact at a time about today, never a guess.
 * Pure; integer paise; days are those in India.
 */
import { budgetState } from './budget';
import { formatCount, formatMonthLong, formatRupees, indiaDayNumber, parseInstant } from './format';
import { recentStart } from './habits';
import { longestBreak, monthRun, spentBy } from './insights';
import { WEEKDAYS, weekdayTotals } from './orderDays';
import { monthOf, type OrderRow } from './summary';

export type Slip = { title: string; detail: string };

/** The slips in the order they come; at least one for anybody who has ordered. */
export function slipsOf(orders: readonly OrderRow[], now: Date, budget: number | null): Slip[] {
  const slips = [
    withoutOrdering(orders, now),
    againstLastMonth(orders, now),
    perDay(orders, now, budget),
    favouriteDay(orders, now),
  ].filter((slip) => slip !== null);
  return slips.length > 0 || orders.length === 0 ? slips : [justOrdered(orders, now)];
}

/** The day of the newest order, counted like today's; one dated ahead of the clock is today's. */
function daysSince(orders: readonly OrderRow[], now: Date): number {
  const last = orders.reduce((day, { ordered_at }) => {
    return Math.max(day, indiaDayNumber(parseInstant(ordered_at)));
  }, -Infinity);
  return Math.max(0, indiaDayNumber(now.getTime()) - last);
}

function withoutOrdering(orders: readonly OrderRow[], now: Date): Slip | null {
  // Today is not over, so it does not count yet.
  const days = daysSince(orders, now) - 1;
  if (orders.length === 0 || days < 1) return null;
  const longest = longestBreak(orders)?.days ?? 0;
  return {
    title: `${formatCount(days, 'day')} without ordering`,
    detail: days >= longest ? 'Your longest yet' : `Your longest is ${longest}`,
  };
}

function againstLastMonth(orders: readonly OrderRow[], now: Date): Slip | null {
  const { spent, before } = monthRun(orders, now, monthOf(now.getTime()));
  if (before === null) return null;
  const change = (spent.at(-1) ?? 0) - spentBy(before.spent, spent.length);
  if (change === 0) return null;
  const than = `${change > 0 ? 'more' : 'less'} than ${formatMonthLong(before.month)}`;
  return {
    title: `${formatRupees(Math.abs(change))} ${than}`,
    detail: 'At this point in the month',
  };
}

function perDay(orders: readonly OrderRow[], now: Date, budget: number | null): Slip | null {
  if (budget === null) return null;
  const run = monthRun(orders, now, monthOf(now.getTime()));
  const { perDay: amount } = budgetState(run, budget, true);
  if (amount === null) return null;
  return {
    title: `${formatRupees(amount)} a day`,
    detail: `Until ${run.days} ${formatMonthLong(run.month)}, to stay in your budget`,
  };
}

/** Only a weekday that is clearly ahead of the others. */
function favouriteDay(orders: readonly OrderRow[], now: Date): Slip | null {
  const since = recentStart(now);
  const recent = orders.filter(({ ordered_at }) => parseInstant(ordered_at) >= since);
  const times = weekdayTotals(recent).map((day) => day.times);
  const most = Math.max(...times);
  const day = times.indexOf(most);
  if (most < 2 || times.lastIndexOf(most) !== day) return null;
  return {
    title: `${WEEKDAYS[day]} is your day`,
    detail: `${most} of your last ${recent.length} orders`,
  };
}

const justOrdered = (orders: readonly OrderRow[], now: Date): Slip => ({
  title: daysSince(orders, now) === 0 ? 'You ordered today' : 'You ordered yesterday',
  detail: 'A day without it starts a new count',
});
