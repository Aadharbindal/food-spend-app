/** The files waiting to be uploaded, as data: what each one is, and the rules about the list. */
import { z } from 'zod';

import { ApiError, errorCopy, isErrorCode, type ErrorCode } from './errors';

/** An unfinished or forgotten file is not kept longer: an invoice holds a name and an address. */
export const KEEP_MS = 24 * 60 * 60 * 1000;

const errorSchema = z
  .object({
    code: z.custom<ErrorCode>((value) => typeof value === 'string' && isErrorCode(value)),
    status: z.number(),
    requestId: z.string().optional(),
  })
  .transform(
    ({ code, status, requestId }) =>
      new ApiError(code, status, requestId === undefined ? {} : { requestId }),
  );

/** One file, also as it is kept on the phone. */
const itemSchema = z.object({
  /** Random. It also names the copy on the phone. */
  id: z.uuid(),
  /** The file's own name: shown in the list, and used for nothing else. */
  name: z.string(),
  /** Who added it; null when nobody was signed in. */
  owner: z.string().nullable(),
  /** Epoch ms, like every time here. */
  addedAt: z.number(),
  state: z.enum(['queued', 'uploading', 'done', 'failed']),
  error: errorSchema.optional(),
  invoiceId: z.string().optional(),
  /** Missing on a `done` item when the invoice named no order. */
  orderId: z.string().optional(),
  /** The API already had this file. */
  duplicate: z.boolean(),
  /**
   * Since when a try of this file has been without an answer: it may have gone through. A
   * `duplicate` answer after that does not mean that the user had the invoice before.
   */
  unansweredSince: z.number().nullable(),
});
export type QueueItem = z.output<typeof itemSchema>;

export const itemsSchema = z.array(itemSchema);

/** Still to be sent, or being sent. */
export const isOpen = ({ state }: QueueItem): boolean =>
  state === 'queued' || state === 'uploading';

/** Whether sending the same file again can help. Only then is its copy kept. */
export function canRetry({ state, error }: QueueItem): boolean {
  return state === 'failed' && error !== undefined && errorCopy(error).action !== 'choose_another';
}

/** The items whose copy has to be on the phone. */
export const needsCopy = (item: QueueItem): boolean => isOpen(item) || canRetry(item);

export const isFresh = ({ addedAt }: QueueItem, now: number): boolean => now - addedAt < KEEP_MS;

/** The list after a start: what was being sent when the app was closed waits again. */
export function afterRestart(items: readonly QueueItem[]): QueueItem[] {
  return items.map((item) => (item.state === 'uploading' ? { ...item, state: 'queued' } : item));
}

/** What `user` takes over when they sign in: their own files, and those nobody owns yet. */
export function claimedBy(items: readonly QueueItem[], user: string): QueueItem[] {
  return items.flatMap((item) =>
    item.owner === null || item.owner === user ? [{ ...item, owner: user }] : [],
  );
}

export function nextToSend(items: readonly QueueItem[], user: string): QueueItem | undefined {
  return items.find(({ state, owner }) => state === 'queued' && owner === user);
}
