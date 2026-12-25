/** A file on the upload list, for tests. */
import type { QueueItem } from '@/lib/uploadQueue';

let made = 0;

export function queueItem(more: Partial<QueueItem> = {}): QueueItem {
  made += 1;
  return {
    id: `item-${made}`,
    name: `Order_${made}.pdf`,
    owner: 'user-a',
    addedAt: 0,
    state: 'queued',
    duplicate: false,
    unansweredSince: null,
    ...more,
  };
}

/** One the API has answered: invoice and order `n`. */
export const doneItem = (n: number, more: Partial<QueueItem> = {}): QueueItem =>
  queueItem({ state: 'done', invoiceId: `invoice-${n}`, orderId: `order-${n}`, ...more });
