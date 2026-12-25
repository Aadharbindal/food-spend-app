/** What the upload screens say, in one place. */
import { restaurantName } from '@/features/orders/orderText';
import { describeError } from '@/lib/errors';
import { formatMoney } from '@/lib/format';
import type { Batch, QueueItem, QueueState } from '@/lib/uploadQueue';
import type { Tone } from '@/ui/tones';

export const count = (n: number, one: string, many = `${one}s`): string =>
  `${n} ${n === 1 ? one : many}`;

export const notAddedTitle = (files: number): string => `${count(files, 'file')} couldn’t be added`;

export const skippedText = (files: number): string =>
  files === 1
    ? 'A file you shared was left out: it was already shared before, or can’t be opened any more. To add it, use “Choose PDFs”.'
    : `${files} files you shared were left out: they were already shared before, or can’t be opened any more. To add them, use “Choose PDFs”.`;

/** When the title does not say it already. */
export const UNUSABLE_TEXT =
  'There was no invoice PDF in what you shared. Share the PDF from Zomato, or use “Choose PDFs”.';

/** The server fails, rather than the connection or one file. */
export const isServerDown = ({ stoppedBy }: QueueState): boolean =>
  stoppedBy !== null && stoppedBy.status >= 500;

const isSettled = ({ state }: QueueItem) => state === 'done' || state === 'failed';
export const settledCount = (items: readonly QueueItem[]): number => items.filter(isSettled).length;

/** The title of the list, and the line under it. */
export function uploadHeading({ items, adding, stoppedBy }: QueueState): {
  title: string;
  progress: string | null;
} {
  const settled = settledCount(items);
  if (items.length === 0) {
    return { title: adding ? 'Getting your files ready' : 'Add your invoices', progress: null };
  }
  if (!adding && settled === items.length) {
    const failed = items.filter(({ state }) => state === 'failed').length;
    return {
      title: failed === 0 ? 'All done' : notAddedTitle(failed),
      progress: null,
    };
  }
  const title =
    stoppedBy === null
      ? `Adding ${count(items.length, 'invoice')}`
      : `${count(items.length - settled, 'invoice')} ready`;
  return { title, progress: `${settled} of ${items.length} done` };
}

/** Of an order as the lists know it. */
type KnownOrder = { merchant_name: string | null; grand_total: number };

export type RowText = {
  /** How it stands. */
  status: string;
  chip: { label: string; tone: Tone } | null;
};

/** One file's line. `order`: its order, once it has been read back. */
export function rowText(item: QueueItem, order: KnownOrder | undefined): RowText {
  switch (item.state) {
    case 'queued':
      return { status: 'Waiting', chip: null };
    case 'uploading':
      return { status: 'Adding', chip: null };
    case 'failed':
      return { status: describeError(item.error), chip: null };
    case 'done':
      if (item.orderId === undefined) {
        return { status: 'Saved, but no order could be read from it', chip: null };
      }
      return {
        status:
          order === undefined
            ? 'Order found'
            : `${restaurantName(order.merchant_name)} · ${formatMoney(order.grand_total)}`,
        chip: doneChip(item),
      };
  }
}

function doneChip({ duplicate, unansweredSince }: QueueItem): RowText['chip'] {
  if (!duplicate) return { label: 'Added', tone: 'saving' };
  // An earlier try may be what added it: only the summary can tell (batchResult).
  if (unansweredSince !== null) return { label: 'Done', tone: 'neutral' };
  return { label: 'Already added', tone: 'neutral' };
}

/** When nothing new came in: said calmly, without a celebration. */
export function nothingNew({ done }: Batch): { title: string; body: string } {
  const withoutOrder = done.filter(({ orderId }) => orderId === undefined).length;
  const known = done.length - withoutOrder;
  if (known === 0) {
    return {
      title: 'No order found',
      body: `${count(withoutOrder, 'invoice was', 'invoices were')} saved, but no order could be read from ${withoutOrder === 1 ? 'it' : 'them'}.`,
    };
  }
  const already =
    known === 1
      ? 'This order was already in your account.'
      : `All ${known} invoices are for orders already in your account.`;
  const unread =
    withoutOrder === 0
      ? ''
      : ` No order could be read from ${count(withoutOrder, 'other invoice')}, which ${withoutOrder === 1 ? 'was' : 'were'} saved.`;
  return { title: 'Already up to date', body: `${already} Nothing was added twice.${unread}` };
}
