import type { budgetToday } from '@/lib/budget';
import { formatCount, formatMonthLong, formatRupees } from '@/lib/format';
import type { Goal, GoalState } from '@/lib/goal';
import type { Week } from '@/lib/week';
import type { TextTone } from '@/ui/primitives/Text';

export type WeekFact = { title: string; note: string; value: string; tone: TextTone };

/** What the page says at its top; `quiet`: the user said they ordered nothing. */
export function weekTitle({ orderCount, daysWithout }: Week, quiet: boolean): string {
  if (orderCount === 0) return quiet ? 'A week without ordering' : 'Nothing added this week';
  if (daysWithout === 0) return 'You ordered every day';
  return `${formatCount(daysWithout, 'day')} without ordering`;
}

/** How a week that is known went by a goal of so many orders a week; null without such a goal. */
export function goalFact(
  { orderCount }: Week,
  over: boolean,
  goal: Goal | null | undefined,
  state: GoalState | null,
): WeekFact | null {
  if (!goal || !state || goal.unit !== 'week') return null;
  const kept = orderCount <= goal.target;
  return {
    title: !kept ? 'Over your goal' : over ? 'Goal kept' : 'Within your goal',
    note: `${formatCount(orderCount, 'order')}, your goal is ${goal.target}`,
    value: state.counted === 0 ? '' : `${state.kept} of ${formatCount(state.counted, 'week')}`,
    tone: kept ? 'emerald' : 'red',
  };
}

/** Against the week before; null when nobody knows what that one cost. */
export function changeFact(week: Week, before: Week, beforeQuiet: boolean): WeekFact | null {
  if (before.orderCount === 0 && !beforeQuiet) return null;
  const less = before.total - week.total;
  return {
    title:
      less === 0
        ? 'As much as the week before'
        : `${less > 0 ? 'Less' : 'More'} than the week before`,
    note: `${formatRupees(before.total)} then`,
    value: less === 0 ? '' : `${formatRupees(Math.abs(less))} ${less > 0 ? 'less' : 'more'}`,
    tone: less >= 0 ? 'emerald' : 'red',
  };
}

export function budgetFact(
  { left, daysToGo }: ReturnType<typeof budgetToday>,
  month: string,
): WeekFact {
  return {
    title: `${left < 0 ? 'Over budget' : 'Left'} in ${formatMonthLong(month)}`,
    note: daysToGo === 0 ? 'Today is its last day' : `${formatCount(daysToGo, 'day')} to go`,
    value: formatRupees(Math.abs(left)),
    tone: left < 0 ? 'red' : 'bone',
  };
}
