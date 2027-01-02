import { useQuery, useQueryClient } from '@tanstack/react-query';

import { useAccount } from '@/features/settings/queries';

export type PhoneValue<Value> = {
  /** Undefined while it is being read. */
  value: Value | undefined;
  /** Changes it: `save` is given whose it is and answers what is kept now. */
  write: (save: (userId: string) => Promise<Value>) => Promise<void>;
};

/**
 * Something this phone keeps for whoever is signed in (phoneStore).
 * @param none what it is for a phone whose storage cannot be read
 */
export function usePhoneValue<Value>(
  name: string,
  read: (userId: string) => Promise<Value>,
  none: Value,
): PhoneValue<Value> {
  const queryClient = useQueryClient();
  const id = useAccount().data?.id;
  const queryKey = [name, id];
  const kept = useQuery({
    queryKey,
    queryFn: () => (id === undefined ? none : read(id).catch(() => none)),
    enabled: id !== undefined,
    staleTime: Infinity,
  });
  return {
    value: kept.data,
    write: async (save) => {
      if (id === undefined) return;
      queryClient.setQueryData(queryKey, await save(id));
    },
  };
}
