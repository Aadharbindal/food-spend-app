/**
 * The monthly budget: kept on this phone (phoneStore), never sent to us, and how a month stands
 * against it. Integer paise.
 */
import { z } from 'zod';

import type { MonthRun } from './insights';
import { phoneStore } from './phoneStore';
import { allMonths, type OrderRow } from './summary';

/** What can be saved, and what the slider goes over. */
export const BUDGET = {
  least: 5000,
  most: 10000000,
  /**
   * The slider, from nothing: it goes to `to`, and for a larger budget to the next whole `grow`.
   * `stride`: how many steps it ticks after.
   */
  slider: { to: 1500000, grow: 500000, step: 5000, stride: 10 },
  /** For somebody whose months say nothing yet. */
  first: 500000,
} as const;

export const {
  read: readBudget,
  save: saveBudget,
  forget: forgetBudget,
} = phoneStore('spendish-budget', 'budget', z.int().min(BUDGET.least).max(BUDGET.most));

/** Where the slider ends when it has to show this budget. */
export function sliderEnd(budget: number): number {
  const { to, grow } = BUDGET.slider;
  return Math.min(BUDGET.most, Math.max(to, Math.ceil(budget / grow) * grow));
}

/** From this share on, Home says how much of the budget is gone. */
const NEARLY = 0.8;
/** The months that say what is usual. */
const USUAL_MONTHS = 5;

/** What a month usually costs: the rounded mean of the last five that are over; null if none is. */
export function usualMonth(orders: readonly OrderRow[], now: Date): number | null {
  const over = allMonths(orders, now).slice(1, 1 + USUAL_MONTHS);
  if (over.length === 0) return null;
  return Math.round(over.reduce((sum, { total }) => sum + total, 0) / over.length);
}

export type BudgetState = {
  /** Spent as a share of the budget; over 1 when it is overspent. */
  share: number;
  /** Under zero when it is overspent. */
  left: number;
  nearly: boolean;
  /** The day of the month on which it was used up; null while some is left. */
  usedUpOn: number | null;
  /** What can be spent on each day still to come, today included; null when the month is over. */
  perDay: number | null;
};

/** `running`: the month is the one we are in, so `run.spent` ends today. */
export function budgetState(
  run: Pick<MonthRun, 'spent' | 'days'>,
  budget: number,
  running: boolean,
): BudgetState {
  const spent = run.spent.at(-1) ?? 0;
  const left = budget - spent;
  const share = spent / budget;
  const usedUp = run.spent.findIndex((soFar) => soFar >= budget);
  const daysToCome = run.days - run.spent.length + 1;
  return {
    share,
    left,
    nearly: share >= NEARLY,
    usedUpOn: usedUp === -1 ? null : usedUp + 1,
    perDay: running && left > 0 ? Math.floor(left / daysToCome) : null,
  };
}
