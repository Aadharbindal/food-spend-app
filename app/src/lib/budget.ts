/**
 * The monthly budget: kept on this phone (phoneStore), never sent to us, and how a month stands
 * against it. Integer paise.
 */
import { z } from 'zod';

import type { AmountRange } from './amountRange';
import { monthRun, type MonthRun } from './insights';
import { phoneStore } from './phoneStore';
import { allMonths, monthOf, type OrderRow, type Summary } from './summary';

/** What can be saved, and what the slider goes over. */
export const BUDGET = {
  least: 5000,
  most: 10000000,
  slider: { to: 1500000, grow: 500000, step: 5000, stride: 10 },
  /** For somebody whose months say nothing yet. */
  first: 500000,
} as const satisfies AmountRange & { first: number };

export const {
  read: readBudget,
  save: saveBudget,
  forget: forgetBudget,
} = phoneStore('spendish-budget', 'budget', z.int().min(BUDGET.least).max(BUDGET.most));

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

/**
 * In how many of these months the budget, as it is today, would have held; null when none counts.
 * They count once they are over, from the month of the first order on.
 */
export function budgetRecord(
  months: Summary['months'],
  first: string,
  now: Date,
  budget: number,
): { under: number; of: number } | null {
  const running = monthOf(now.getTime());
  const over = months.filter(({ month }) => month >= first && month < running);
  if (over.length === 0) return null;
  return { under: over.filter(({ total }) => total <= budget).length, of: over.length };
}

/** The limit (80%, or all of it) that spending from `before` to `after` went past; null if none. */
export function budgetCrossed(
  before: number,
  after: number,
  budget: number,
): 'nearly' | 'usedUp' | null {
  const passed = (limit: number) => before < limit && after >= limit;
  if (passed(budget)) return 'usedUp';
  return passed(budget * NEARLY) ? 'nearly' : null;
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

/** How the running month stands, and how many days it still has after today. */
export function budgetToday(
  orders: readonly OrderRow[],
  now: Date,
  budget: number,
): BudgetState & { spent: number; daysToGo: number } {
  const run = monthRun(orders, now, monthOf(now.getTime()));
  return {
    ...budgetState(run, budget, true),
    spent: run.spent.at(-1) ?? 0,
    daysToGo: run.days - run.spent.length,
  };
}
