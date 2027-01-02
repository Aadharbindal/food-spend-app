/**
 * What the weekly notification says. A phone cannot work a text out at the moment it fires, so the
 * next weeks' are made ahead, each time the app opens or the orders change.
 */
import { formatCount, formatMonthLong, formatRupees, indiaDayNumber } from './format';
import { periodStart } from './periods';
import type { ReminderTime } from './phoneSettings';
import { monthOf } from './summary';
import { weekOf, weekToShow, type DatedOrder } from './week';

/** After this many weeks without the app being opened, it leaves the user alone. */
export const WEEKS_AHEAD = 8;

export type WeekNotice = { at: Date; title: string; body: string };

export type NoticeFacts = {
  orders: readonly DatedOrder[];
  /** What is left of the running month's budget; null without one. */
  budgetLeft: number | null;
  /** The user allows amounts on it, and is not hiding them. */
  amounts: boolean;
};

/** The next times it comes, by the phone's clock. */
function nextTimes({ weekday, hour, minute }: ReminderTime, now: Date): Date[] {
  const ahead = (weekday - now.getDay() + 7) % 7;
  const at = (weeks: number) =>
    new Date(now.getFullYear(), now.getMonth(), now.getDate() + ahead + weeks * 7, hour, minute);
  const first = at(0).getTime() > now.getTime() ? 0 : 1;
  return Array.from({ length: WEEKS_AHEAD }, (_, index) => at(first + index));
}

/** Only the next one can know anything: what is ordered after it is not known yet. */
export function weekNotices(time: ReminderTime, facts: NoticeFacts, now: Date): WeekNotice[] {
  return nextTimes(time, now).map((at, index) => ({
    at,
    ...(index === 0 ? nextText(at, facts, now) : asks(at)),
  }));
}

/** `this week` or `last week`: which one the page is about on that day. */
function weekName(at: Date): string {
  const day = indiaDayNumber(at.getTime());
  return weekToShow(day) === periodStart('week', day) ? 'this week' : 'last week';
}

const asks = (at: Date) => ({
  title: `Did you order ${weekName(at)}?`,
  body: 'Add the invoices to keep your numbers right.',
});

function nextText(at: Date, { orders, budgetLeft, amounts }: NoticeFacts, now: Date) {
  const day = indiaDayNumber(at.getTime());
  const { orderCount, total } = weekOf(orders, weekToShow(day), day);
  if (orderCount === 0) return asks(at);
  const body = `${formatCount(orderCount, 'order')} added so far. Is anything missing?`;
  if (!amounts) return { title: 'Your week is ready', body };
  const spent = `${formatRupees(total)} ${weekName(at)}`;
  // By then another month may have begun, with all of its budget left.
  const left =
    budgetLeft !== null && budgetLeft >= 0 && monthOf(at.getTime()) === monthOf(now.getTime())
      ? `, ${formatRupees(budgetLeft)} left in ${formatMonthLong(monthOf(at.getTime()))}`
      : '';
  return { title: `${spent}${left}`, body };
}
