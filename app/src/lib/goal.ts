/**
 * The saving goal: how often the user wants to order, kept on this phone (phoneStore) and never
 * sent to us, and how the weeks or months since have gone. Integer paise.
 */
import { z } from 'zod';

import { indiaDayNumber, parseInstant } from './format';
import type { Pace } from './habits';
import { mondaysBetween, periodAfter, periodStart } from './periods';
import { phoneStore } from './phoneStore';
import type { DatedOrder } from './week';

const goalSchema = z
  .object({
    unit: z.enum(['week', 'month']),
    /** Orders in one unit, and what one cost, when the goal was made: they stay as they were. */
    times: z.int().min(1).max(1000),
    perOrder: z.int().min(0),
    target: z.int().min(0),
    /** The first day of the first period that counts, as `indiaDayNumber` counts days. */
    from: z.int().min(0),
  })
  .refine(({ target, times }) => target < times);

export type Goal = z.infer<typeof goalSchema>;

export const {
  read: readGoal,
  save: saveGoal,
  forget: forgetGoal,
} = phoneStore<Goal>('spendish-goal', 'goal', goalSchema);

/** How many of the periods that are over are shown. */
const SHOWN = 4;

/** A goal made today. Half a week always looks like a success, so the first whole one counts. */
export function makeGoal(pace: Pace, target: number, today: number): Goal {
  const start = periodStart(pace.unit, today);
  return { ...pace, target, from: start === today ? start : periodAfter(pace.unit, start) };
}

export type GoalPeriod = {
  start: number;
  /** Null when nothing was added and the user did not say there was nothing: nobody knows. */
  orders: number | null;
};

export type GoalState = {
  saved: number;
  /** The periods the saving is from. */
  counted: number;
  kept: number;
  /** The last ones that are over, oldest first. */
  past: GoalPeriod[];
  /** The orders of the running period, and how many are left in it; under zero past the goal. */
  running: { orders: number; left: number };
};

/** @param quietWeeks the Mondays of the weeks the user said they ordered nothing in */
export function goalState(
  goal: Goal,
  orders: readonly Pick<DatedOrder, 'ordered_at'>[],
  quietWeeks: readonly number[],
  today: number,
): GoalState {
  const { unit, times, perOrder, target, from } = goal;
  const perPeriod = new Map<number, number>();
  for (const { ordered_at } of orders) {
    const start = periodStart(unit, indiaDayNumber(parseInstant(ordered_at)));
    perPeriod.set(start, (perPeriod.get(start) ?? 0) + 1);
  }
  const quiet = new Set(quietWeeks);
  const now = periodStart(unit, today);
  const over: GoalPeriod[] = [];
  for (let start = from; start < now; start = periodAfter(unit, start)) {
    const saidNone = mondaysBetween(start, periodAfter(unit, start)).every((day) => quiet.has(day));
    over.push({ start, orders: perPeriod.get(start) ?? (saidNone ? 0 : null) });
  }
  const known = over.flatMap(({ orders: count }) => (count === null ? [] : [count]));
  const running = perPeriod.get(now) ?? 0;
  return {
    saved: known.reduce((sum, count) => sum + Math.max(0, times - count) * perOrder, 0),
    counted: known.length,
    kept: known.filter((count) => count <= target).length,
    past: over.slice(-SHOWN),
    running: { orders: running, left: target - running },
  };
}
