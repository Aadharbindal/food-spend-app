import { useQuery, useQueryClient } from '@tanstack/react-query';
import { clearLastNotificationResponse, useLastNotificationResponse } from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect } from 'react';

import type { ReminderTime } from '@/lib/phoneSettings';
import { askToNotify, isReminder, keepReminder, mayNotify } from '@/lib/reminder';

const MAY_NOTIFY = ['mayNotify'];

/** Whether Android lets the app notify; undefined until it said. Asked again on every return. */
export function useMayNotify() {
  const queryClient = useQueryClient();
  return {
    allowed: useQuery({ queryKey: MAY_NOTIFY, queryFn: mayNotify }).data,
    ask: async (): Promise<boolean> => {
      const allowed = await askToNotify().catch(() => false);
      queryClient.setQueryData(MAY_NOTIFY, allowed);
      return allowed;
    },
  };
}

/**
 * Keeps the phone's reminder as the user set it, for as long as they are signed in, and opens the
 * upload when it is tapped, also when that is what opened the app.
 */
export function useReminder(reminder: ReminderTime | null | undefined): void {
  const { allowed } = useMayNotify();
  useEffect(() => {
    if (reminder === undefined || allowed === undefined) return;
    void keepReminder(allowed ? reminder : null);
  }, [reminder, allowed]);

  const response = useLastNotificationResponse();
  const tapped = isReminder(response);
  useEffect(() => {
    if (!tapped) return;
    clearLastNotificationResponse();
    router.navigate('/upload');
  }, [tapped]);
}
