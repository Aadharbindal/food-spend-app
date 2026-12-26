/** What the upload screens say, in one place. */
import { restaurantName } from '@/features/orders/orderText';
import { describeError } from '@/lib/errors';
import { formatCount, formatMoney } from '@/lib/format';
import { NO_NEWS, type ShareNews } from '@/lib/shareNews';
import type { Batch, QueueItem, QueueState } from '@/lib/uploadQueue';
import type { Tone } from '@/ui/tones';

import { whyStopped } from './whyStopped';

export const notAddedTitle = (files: number): string =>
  `${formatCount(files, 'file')} couldn’t be added`;

const leftOut = (files: number): string =>
  files === 1 ? 'A file you shared was left out' : `${files} files you shared were left out`;

export const unreadableText = (files: number): string =>
  files === 1
    ? `${leftOut(files)}: it can’t be opened any more. To add it, use “Choose PDFs”.`
    : `${leftOut(files)}: they can’t be opened any more. To add them, use “Choose PDFs”.`;

/**
 * Android can hand over an old share by itself, so this claims neither a loss nor that anybody has
 * just shared something. `one`: how a single file is called.
 */
const sharedBefore = (files: number, one: string): string =>
  files === 1
    ? `${one} was shared before, so it wasn’t added again.`
    : `${files} PDFs were shared before, so they weren’t added again.`;

export const knownText = (files: number): string =>
  `${sharedBefore(files, 'This PDF')} To add ${files === 1 ? 'it' : 'them'} anyway, use “Choose PDFs”.`;

/** When the title does not say it already. */
export const UNUSABLE_TEXT =
  'There was no invoice PDF in what you shared. Share the PDF from Zomato, or use “Choose PDFs”.';

const isSettled = ({ state }: QueueItem) => state === 'done' || state === 'failed';
export const settledCount = (items: readonly QueueItem[]): number => items.filter(isSettled).length;
const failedCount = (items: readonly QueueItem[]): number =>
  items.filter(({ state }) => state === 'failed').length;

/** Whether the list holds nothing but files that could not be added. */
export const isAllFailed = ({ items, adding }: QueueState): boolean =>
  !adding && items.length > 0 && failedCount(items) === items.length;

/**
 * For Home: the files that wait, are being added or failed, and how many shared ones were not
 * taken; null when there are none.
 */
export function uploadsText(queue: QueueState, news: ShareNews | null): string | null {
  const { known, unreadable } = news ?? NO_NEWS;
  const { items, adding } = queue;
  const open = items.length - settledCount(items);
  const failed = failedCount(items);
  const parts: string[] = [];
  if (open > 0) {
    const stop = whyStopped(queue);
    const files = formatCount(open, 'invoice');
    parts.push(stop === null ? `Adding ${files}.` : `${files} waiting. ${stop.why}`);
  } else if (adding) {
    parts.push('Getting your files ready.');
  }
  if (failed > 0) parts.push(`${notAddedTitle(failed)}.`);
  if (unreadable > 0) parts.push(`${leftOut(unreadable)}.`);
  if (known > 0) parts.push(sharedBefore(known, 'A PDF'));
  return parts.length === 0 ? null : parts.join(' ');
}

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
    const failed = failedCount(items);
    return {
      title: failed === 0 ? 'All done' : notAddedTitle(failed),
      progress: null,
    };
  }
  const title =
    stoppedBy === null
      ? `Adding ${formatCount(items.length, 'invoice')}`
      : `${formatCount(items.length - settled, 'invoice')} ready`;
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
      body: `${formatCount(withoutOrder, 'invoice was', 'invoices were')} saved, but no order could be read from ${withoutOrder === 1 ? 'it' : 'them'}.`,
    };
  }
  const already =
    known === 1
      ? 'This order was already in your account.'
      : `All ${known} invoices are for orders already in your account.`;
  const unread =
    withoutOrder === 0
      ? ''
      : ` No order could be read from ${formatCount(withoutOrder, 'other invoice')}, which ${withoutOrder === 1 ? 'was' : 'were'} saved.`;
  return { title: 'Already up to date', body: `${already} Nothing was added twice.${unread}` };
}
