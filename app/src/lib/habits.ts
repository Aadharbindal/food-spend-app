/** How often somebody orders, and what ordering less often would save. Paise, whole numbers. */
import { parseInstant } from './format';
import type { OrderRow } from './summary';

const DAY_MS = 24 * 60 * 60 * 1000;
/** Habits are read from the last 90 days: older ones may be over. */
const RECENT_DAYS = 90;
/** A few orders in the first days are not a pace yet, so at least four weeks count. */
const LEAST_DAYS = 28;
const DAYS_A_MONTH = 365 / 12;
/** Under twice a week, or a month, there is nothing to order less often. */
const LEAST_TIMES = 2;

export type Pace = {
  unit: 'week' | 'month';
  /** Orders in one `unit`, rounded. */
  times: number;
  /** What an order costs on average. */
  perOrder: number;
};

const UNITS = [
  { unit: 'week', days: 7 },
  { unit: 'month', days: DAYS_A_MONTH },
] as const;
const PER_YEAR: Record<Pace['unit'], number> = { week: 52, month: 12 };

/** Since when (epoch ms) orders say something about today's habits. */
export function recentStart(now: Date): number {
  return now.getTime() - RECENT_DAYS * DAY_MS;
}

/** How often the user has ordered lately; null when that is hardly ever. */
export function orderPace(
  orders: readonly Pick<OrderRow, 'ordered_at' | 'grand_total'>[],
  now: Date,
): Pace | null {
  const dated = orders.map(({ ordered_at, grand_total }) => ({
    at: parseInstant(ordered_at),
    grand_total,
  }));
  const recent = dated.filter(({ at }) => at >= recentStart(now));
  if (recent.length === 0) return null;
  const since = dated.reduce((oldest, { at }) => Math.min(oldest, at), now.getTime());
  const days = Math.min(RECENT_DAYS, Math.max(LEAST_DAYS, (now.getTime() - since) / DAY_MS));
  const spent = recent.reduce((total, { grand_total }) => total + grand_total, 0);
  for (const { unit, days: unitDays } of UNITS) {
    const times = Math.round((recent.length * unitDays) / days);
    if (times >= LEAST_TIMES) return { unit, times, perOrder: Math.round(spent / recent.length) };
  }
  return null;
}

/** What `target` orders a week (or month) instead of the usual number save in a year. */
export function yearlySaving({ unit, times, perOrder }: Pace, target: number): number {
  return Math.max(0, times - target) * perOrder * PER_YEAR[unit];
}
