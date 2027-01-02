import { usePhoneValue } from '@/features/account/usePhoneValue';
import { forgetGoal, readGoal, saveGoal, type Goal } from '@/lib/goal';
import { addQuietWeek, readQuietWeeks } from '@/lib/quietWeeks';
import { useSampleMode } from '@/lib/sampleMode';

export type GoalSetting = {
  /** Null: none is set. Undefined while it is being read. */
  goal: Goal | null | undefined;
  /** Null takes it away. Undefined where there can be none: with the sample orders. */
  change: ((next: Goal | null) => Promise<void>) | undefined;
};

/** The saving goal, as this phone knows it. */
export function useGoal(): GoalSetting {
  const sampled = useSampleMode();
  const { value, write } = usePhoneValue<Goal | null>(
    'goal',
    async (id) => (await readGoal(id)) ?? null,
    null,
  );
  if (sampled) return { goal: null, change: undefined };
  return {
    goal: value,
    change: (next) =>
      write(async (id) => {
        await (next === null ? forgetGoal() : saveGoal(id, next));
        return next;
      }),
  };
}

const NO_WEEKS: number[] = [];

export type QuietWeeks = {
  /** Their Mondays. */
  weeks: number[];
  /** Undefined with the sample orders: nothing is said about those. */
  add: ((monday: number) => Promise<void>) | undefined;
};

/** The weeks the user said they ordered nothing in. */
export function useQuietWeeks(): QuietWeeks {
  const sampled = useSampleMode();
  const { value, write } = usePhoneValue('quietWeeks', readQuietWeeks, NO_WEEKS);
  if (sampled) return { weeks: NO_WEEKS, add: undefined };
  return {
    weeks: value ?? NO_WEEKS,
    add: (monday) => write((id) => addQuietWeek(id, monday)),
  };
}
