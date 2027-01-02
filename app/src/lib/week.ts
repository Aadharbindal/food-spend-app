/** What the page about one week says. Amounts are integer paise, days are those in India. */
import { indiaDayNumber, parseInstant } from './format';
import { periodStart, WEEK_DAYS } from './periods';
import type { OrderRow } from './summary';

export type DatedOrder = Pick<OrderRow, 'id' | 'ordered_at' | 'grand_total'>;

export type WeekDay = { day: number; total: number; orderIds: string[] };
export type Week = {
  /** Its Monday, as `indiaDayNumber` counts days. */
  start: number;
  /** Monday first; always seven. */
  days: WeekDay[];
  orderCount: number;
  total: number;
  /** Days that are over, or today, on which nothing was ordered. */
  daysWithout: number;
};

/** From the weekend on, the page is about the running week; before, about the last one. */
const WEEKEND = 5;

/** The Monday of the week there is something to say about. */
export function weekToShow(today: number): number {
  const monday = periodStart('week', today);
  return today - monday >= WEEKEND ? monday : monday - WEEK_DAYS;
}

export function weekOf(orders: readonly DatedOrder[], start: number, today: number): Week {
  const days = Array.from({ length: WEEK_DAYS }, (_, index): WeekDay => ({
    day: start + index,
    total: 0,
    orderIds: [],
  }));
  for (const { id, ordered_at, grand_total } of orders) {
    const day = days[indiaDayNumber(parseInstant(ordered_at)) - start];
    if (day === undefined) continue;
    day.total += grand_total;
    day.orderIds.push(id);
  }
  return {
    start,
    days,
    orderCount: days.reduce((count, { orderIds }) => count + orderIds.length, 0),
    total: days.reduce((sum, { total }) => sum + total, 0),
    daysWithout: days.filter(({ day, orderIds }) => day <= today && orderIds.length === 0).length,
  };
}
