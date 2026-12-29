import { useQuery, useQueryClient } from '@tanstack/react-query';

import { useAccount } from '@/features/settings/queries';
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
  const queryClient = useQueryClient();
  const sampled = useSampleMode();
  const id = useAccount().data?.id;
  const queryKey = ['budget', id];
  const kept = useQuery({
    queryKey,
    // A phone whose storage cannot be read has none.
    queryFn: async () => (id && (await readBudget(id).catch(() => undefined))) || null,
    enabled: id !== undefined,
    staleTime: Infinity,
  });
  if (sampled) return { budget: SAMPLE_BUDGET, change: undefined };
  return {
    budget: kept.data,
    change: async (next) => {
      if (id === undefined) return;
      await (next === null ? forgetBudget() : saveBudget(id, next));
      queryClient.setQueryData(queryKey, next);
    },
  };
}
