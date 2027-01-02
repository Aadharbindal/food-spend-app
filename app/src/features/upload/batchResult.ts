/**
 * What a finished batch added, read back from the database (never worked out from what was sent):
 * only orders that are new count.
 */
import { useQuery } from '@tanstack/react-query';

import { readFailed } from '@/features/orders/queries';
import { DISH_CATEGORIES, dishCategory, type DishCategory } from '@/lib/dishes';
import { parseInstant } from '@/lib/format';
import type { OrderRow } from '@/lib/summary';
import { supabase } from '@/lib/supabase';
import type { QueueItem } from '@/lib/uploadQueue';

export type BatchResult = {
  orders: number;
  /** The orders themselves. */
  added: OrderRow[];
  /** Integer paise. */
  spent: number;
  fees: number;
  /** Dish lines, as an order's page counts them. */
  dishes: number;
  /** What was ordered, for the photos: no dish twice. */
  photos: DishCategory[];
};

/** IDs per request: they travel in its address, which must not get too long. */
const CHUNK = 50;
/** How far the phone's clock and the server's may disagree. */
const CLOCK_SLACK_MS = 5 * 60 * 1000;

const COLUMNS =
  'id, ordered_at, grand_total, fee_total, order_items(raw_name, line_kind), invoices!invoices_order_fk(id, uploaded_at)';

async function readOrders(ids: string[]) {
  const { data, error, status } = await supabase.from('orders').select(COLUMNS).in('id', ids);
  if (error !== null) throw await readFailed(status);
  return data;
}
type Row = Awaited<ReturnType<typeof readOrders>>[number];

/**
 * Whether this upload is what brought the invoice in. The API calls a file a duplicate also when
 * an earlier try of the same upload went through and only its answer was lost, so then the time
 * the invoice was saved decides.
 */
function broughtIn(item: QueueItem, uploadedAt: string): boolean {
  if (!item.duplicate) return true;
  return (
    item.unansweredSince !== null &&
    parseInstant(uploadedAt) >= item.unansweredSince - CLOCK_SLACK_MS
  );
}

/**
 * An order is new when every invoice it has came with this batch. Another copy of an invoice, with
 * different bytes, is a new file to the API but not a new order.
 */
function isNewOrder({ invoices }: Row, batch: ReadonlyMap<string, QueueItem>): boolean {
  return invoices.every(({ id, uploaded_at }) => {
    const item = batch.get(id);
    return item !== undefined && broughtIn(item, uploaded_at);
  });
}

export async function fetchBatchResult(done: readonly QueueItem[]): Promise<BatchResult> {
  const batch = new Map<string, QueueItem>();
  for (const item of done) {
    // The same file twice in one batch: the first one brought it in.
    if (item.invoiceId !== undefined && !batch.has(item.invoiceId)) {
      batch.set(item.invoiceId, item);
    }
  }
  const ids = [...new Set(done.flatMap(({ orderId }) => (orderId === undefined ? [] : [orderId])))];
  const added: Row[] = [];
  for (let from = 0; from < ids.length; from += CHUNK) {
    const rows = await readOrders(ids.slice(from, from + CHUNK));
    added.push(...rows.filter((row) => isNewOrder(row, batch)));
  }
  const dishes = added.flatMap(({ order_items }) =>
    order_items.filter(({ line_kind }) => line_kind === 'item'),
  );
  const ordered = new Set(dishes.map(({ raw_name }) => dishCategory(raw_name)));
  return {
    orders: added.length,
    added: added.map(({ id, ordered_at, grand_total, fee_total }) => ({
      id,
      ordered_at,
      grand_total,
      fee_total,
    })),
    spent: added.reduce((sum, { grand_total }) => sum + grand_total, 0),
    fees: added.reduce((sum, { fee_total }) => sum + fee_total, 0),
    dishes: dishes.length,
    photos: DISH_CATEGORIES.filter((category) => ordered.has(category)),
  };
}

export function useBatchResult(done: readonly QueueItem[]) {
  return useQuery({
    queryKey: ['batch-result', done.map(({ id }) => id)],
    queryFn: () => fetchBatchResult(done),
    // It says what happened then: it does not change, and is not celebrated twice.
    staleTime: Infinity,
  });
}
