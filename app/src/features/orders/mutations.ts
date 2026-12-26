/**
 * Changing orders: every write goes through the API (M3 spec 7.3). Nothing cached is patched: after
 * a write the order and the list are read again. Also after a failed one, since a lost answer may
 * hide a write that went through.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useCallback, useRef } from 'react';
import { z } from 'zod';

import { apiFetch } from '@/lib/api';
import { ApiError } from '@/lib/errors';
import type { components } from '@/types/api';

import { orderQueryKey, ORDERS_QUERY_KEY } from './queries';

type Schemas = components['schemas'];
export type OrderPatch = Schemas['OrderPatch'];
export type Report = Schemas['FeedbackIn'];

const JSON_BODY = { 'Content-Type': 'application/json' };
/** Only checked to be an order: the screen shows what is read back. */
const correctedOrder: z.ZodType<Pick<Schemas['OrderOut'], 'id'>> = z.object({ id: z.string() });
const recordedReport: z.ZodType<Schemas['FeedbackOut']> = z.object({
  feedback_id: z.string(),
  status: z.literal('open'),
  pinned_at: z.string().nullable(),
});

async function correctOrder(orderId: string, patch: OrderPatch): Promise<void> {
  await apiFetch(`/v1/orders/${orderId}`, {
    schema: correctedOrder,
    method: 'PATCH',
    headers: JSON_BODY,
    body: JSON.stringify(patch),
  });
}

async function reportProblem(report: Report): Promise<void> {
  await apiFetch('/v1/feedback', {
    schema: recordedReport,
    method: 'POST',
    headers: JSON_BODY,
    body: JSON.stringify(report),
  });
}

/** Deletes; what is already gone counts as deleted (an earlier answer may have been lost). */
async function remove(path: string): Promise<void> {
  try {
    await apiFetch(path, { schema: z.undefined(), method: 'DELETE' });
  } catch (error) {
    if (!(error instanceof ApiError && error.code === 'not_found')) throw error;
  }
}

export type OrderWrite<Input> = {
  /** Sends it, unless one is already on its way. `onDone` runs once it went through. */
  run: (input: Input, onDone?: () => void) => void;
  busy: boolean;
  error: Error | null;
  /** Forgets the last error. */
  reset: () => void;
};

/**
 * A write about one order. `leaves`: the order is gone after it, so its screen, which may still be
 * sliding away, does not read it again.
 */
function useOrderWrite<Input>(
  orderId: string,
  write: (input: Input) => Promise<void>,
  { leaves = false }: { leaves?: boolean } = {},
): OrderWrite<Input> {
  const queryClient = useQueryClient();
  const running = useRef(false);
  const { mutate, isPending, error, reset } = useMutation({
    mutationFn: ({ input }: { input: Input; onDone?: (() => void) | undefined }) => write(input),
    // Without a connection it fails at once and says so, rather than waiting for one.
    networkMode: 'always',
    onSuccess: (_, { onDone }) => onDone?.(),
    onSettled: (_, failure) => {
      running.current = false;
      const refetchType = leaves && failure === null ? 'none' : 'active';
      void queryClient.invalidateQueries({ queryKey: orderQueryKey(orderId), refetchType });
      void queryClient.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
    },
  });
  const run = useCallback(
    (input: Input, onDone?: () => void) => {
      // A second tap can come before the button is drawn as busy.
      if (running.current) return;
      running.current = true;
      mutate({ input, onDone });
    },
    [mutate],
  );
  return { run, busy: isPending, error, reset };
}

export function useCorrectOrder(orderId: string): OrderWrite<OrderPatch> {
  return useOrderWrite(orderId, (patch: OrderPatch) => correctOrder(orderId, patch));
}

/** "Something's wrong" on one of the order's invoices; it may keep that invoice's PDF. */
export function useReportProblem(orderId: string): OrderWrite<Report> {
  return useOrderWrite(orderId, reportProblem);
}

export function useDeleteOrder(orderId: string): OrderWrite<void> {
  return useOrderWrite(orderId, () => remove(`/v1/orders/${orderId}`), { leaves: true });
}

/** Deletes one of the order's invoices, by its ID, with its PDF. */
export function useDeleteInvoice(orderId: string): OrderWrite<string> {
  return useOrderWrite(orderId, (invoiceId: string) => remove(`/v1/invoices/${invoiceId}`));
}
