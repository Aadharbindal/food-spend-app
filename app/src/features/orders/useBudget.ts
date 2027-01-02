import { usePhoneValue } from '@/features/account/usePhoneValue';
import { forgetBudget, readBudget, saveBudget } from '@/lib/budget';
import { useSampleMode } from '@/lib/sampleMode';

import { SAMPLE_BUDGET } from './sampleOrders';

export type Budget = {
  /** Null: none is set. Undefined while it is being read. */
  budget: number | null | undefined;
  /** Null takes it away. Undefined where it cannot be changed: it is the samples'. */
  change: ((next: number | null) => Promise<void>) | undefined;
};

/** The user's monthly budget, as this phone knows it. */
export function useBudget(): Budget {
  const sampled = useSampleMode();
  const { value, write } = usePhoneValue<number | null>(
    'budget',
    async (id) => (await readBudget(id)) ?? null,
    null,
  );
  if (sampled) return { budget: SAMPLE_BUDGET, change: undefined };
  return {
    budget: value,
    change: (next) =>
      write(async (id) => {
        await (next === null ? forgetBudget() : saveBudget(id, next));
        return next;
      }),
  };
}
