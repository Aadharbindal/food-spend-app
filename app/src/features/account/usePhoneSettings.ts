import { useQuery, useQueryClient } from '@tanstack/react-query';

import { useAccount } from '@/features/settings/queries';
import { amountsHidden } from '@/lib/amountsHidden';
import { NO_SETTINGS, readSettings, saveSettings, type PhoneSettings } from '@/lib/phoneSettings';

export type PhoneSettingsState = {
  /** Undefined while they are being read. */
  settings: PhoneSettings | undefined;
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
      // A phone whose storage cannot be read has none.
      const settings =
        id === undefined ? NO_SETTINGS : await readSettings(id).catch(() => NO_SETTINGS);
      // Here, so that no amount is written before it is known.
      amountsHidden.set(settings.amountsHidden);
      return settings;
    },
    enabled: id !== undefined,
    staleTime: Infinity,
  });
  const reading = account.isPending || (id !== undefined && kept.isPending);
  const settings = reading ? undefined : (kept.data ?? NO_SETTINGS);
  return {
    settings,
    change: async (part) => {
      if (id === undefined || settings === undefined) return;
      const next = { ...settings, ...part };
      await saveSettings(id, next);
      queryClient.setQueryData(queryKey, next);
      amountsHidden.set(next.amountsHidden);
    },
  };
}
