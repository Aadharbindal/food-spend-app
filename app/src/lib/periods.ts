/**
 * Calendar weeks (Monday to Sunday) and months in India. A period is named by its first day, as
 * `indiaDayNumber` counts days.
 */
import type { Pace } from './habits';

export type Unit = Pace['unit'];

export const WEEK_DAYS = 7;
const DAY_MS = 24 * 60 * 60 * 1000;
/** Day 0, 1 January 1970, was a Thursday: three days after a Monday. */
const DAYS_SINCE_MONDAY = 3;

/** The day as a `Date` to read with the `getUTC*` methods. */
export const dateOfDay = (day: number): Date => new Date(day * DAY_MS);

const firstOfMonth = (day: number, later: number): number => {
  const date = dateOfDay(day);
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + later, 1) / DAY_MS;
};

/** The first day of the week or month a day is in. */
export const periodStart = (unit: Unit, day: number): number =>
  unit === 'week' ? day - ((day + DAYS_SINCE_MONDAY) % WEEK_DAYS) : firstOfMonth(day, 0);

/** `steps` periods after this one, or before it when negative. */
export const periodAfter = (unit: Unit, start: number, steps = 1): number =>
  unit === 'week' ? start + steps * WEEK_DAYS : firstOfMonth(start, steps);

/** The Mondays from one day up to, but not including, another. */
export function mondaysBetween(from: number, until: number): number[] {
  const mondays: number[] = [];
  const first = periodStart('week', from);
  for (let day = first < from ? first + WEEK_DAYS : first; day < until; day += WEEK_DAYS) {
    mondays.push(day);
  }
  return mondays;
}
