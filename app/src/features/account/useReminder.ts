import { useQuery, useQueryClient } from '@tanstack/react-query';
import { clearLastNotificationResponse, useLastNotificationResponse } from 'expo-notifications';
import { router } from 'expo-router';
import { useEffect, useMemo } from 'react';

import { useOrders } from '@/features/orders/queries';
import { useBudget } from '@/features/orders/useBudget';
import { budgetToday } from '@/lib/budget';
import { useNow } from '@/lib/foreground';
import type { PhoneSettings } from '@/lib/phoneSettings';
import { askToNotify, isReminder, keepReminder, mayNotify } from '@/lib/reminder';
import { useSampleMode } from '@/lib/sampleMode';
import { weekNotices } from '@/lib/weekNotices';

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
 * Keeps the weekly notification as the user set it and true to their orders, for as long as they
 * are signed in, and opens their week when it is tapped, also when that is what opened the app.
 */
export function useReminder(settings: PhoneSettings | undefined): void {
  const { allowed } = useMayNotify();
  const notices = useNotices(settings);
  useEffect(() => {
    if (notices === undefined || allowed === undefined) return;
    void keepReminder(allowed ? notices : []);
  }, [notices, allowed]);

  const response = useLastNotificationResponse();
  const tapped = isReminder(response);
  useEffect(() => {
    if (!tapped) return;
    clearLastNotificationResponse();
    router.navigate('/week');
  }, [tapped]);
}

const NO_ORDERS: never[] = [];

/** Undefined while it is not known what they should say: then those set before stay. */
function useNotices(settings: PhoneSettings | undefined) {
  const sampled = useSampleMode();
  const query = useOrders();
  const { budget } = useBudget();
  const now = useNow();
  // Without the orders they can still ask.
  const orders = query.data ?? (query.isError ? NO_ORDERS : undefined);
  return useMemo(() => {
    if (settings === undefined || sampled) return undefined;
    const { reminder, reminderAmounts, amountsHidden } = settings;
    if (reminder === null) return [];
    if (orders === undefined || budget === undefined) return undefined;
    const today = new Date(now);
    const budgetLeft = budget === null ? null : budgetToday(orders, today, budget).left;
    const amounts = reminderAmounts && !amountsHidden;
    return weekNotices(reminder, { orders, budgetLeft, amounts }, today);
  }, [settings, sampled, orders, budget, now]);
}
