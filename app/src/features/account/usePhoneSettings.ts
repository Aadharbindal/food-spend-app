import { useQuery, useQueryClient } from '@tanstack/react-query';

import { useAccount } from '@/features/settings/queries';
import { amountsHidden } from '@/lib/amountsHidden';
import { readSettings, saveSettings, type PhoneSettings } from '@/lib/phoneSettings';

export type PhoneSettingsState = {
  /** Undefined while they are being read, and when that failed. */
  settings: PhoneSettings | undefined;
  /** Whether there is a lock could not be found out, so there has to be one. */
  unreadable: boolean;
  readAgain: () => void;
  /** Rejects when the phone could not keep it; then nothing has changed. */
  change: (part: Partial<PhoneSettings>) => Promise<void>;
};

/** How the app behaves on this phone for whoever is signed in. */
export function usePhoneSettings(): PhoneSettingsState {
  const queryClient = useQueryClient();
  const account = useAccount();
  const id = account.data?.id;
  const queryKey = ['phoneSettings', id];
  const kept = useQuery({
    queryKey,
    queryFn: async () => {
      if (id === undefined) throw new Error('no account');
      const settings = await readSettings(id).catch((error: unknown) => {
        // They may have been hidden.
        amountsHidden.set(true);
        throw error;
      });
      amountsHidden.set(settings.amountsHidden);
      return settings;
    },
    enabled: id !== undefined,
    staleTime: Infinity,
  });
  const settings = kept.data;
  const noAccount = !account.isPending && id === undefined;
  return {
    settings,
    unreadable: settings === undefined && (noAccount || kept.isError),
    readAgain: () => void (noAccount ? account.refetch() : kept.refetch()),
    change: async (part) => {
      // What is kept must never be written over by what was not read.
      if (id === undefined || settings === undefined) throw new Error('settings not read');
      const next = { ...settings, ...part };
      await saveSettings(id, next);
      queryClient.setQueryData(queryKey, next);
      amountsHidden.set(next.amountsHidden);
    },
  };
}
