/**
 * The upload queue (spec 7.5): invoice PDFs, sent one at a time in the order they were added.
 *
 * It lives outside React, so uploads go on whatever screen is open, and on the phone's storage
 * (queueFiles), so they go on after a restart. Every file belongs to the user who added it, or to
 * the next one who signs in when nobody was signed in; it is never sent as anybody else.
 *
 * A file the API refuses is `failed` and the next one goes. What would refuse them all stops the
 * queue instead, with every file kept: no connection, too many requests, a session that ended, a
 * server that keeps failing.
 */
import { onlineManager } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';
import { useMemo, useSyncExternalStore } from 'react';

import { ApiError, isServerDown, toApiError, type ErrorCode } from './errors';
import { uploadInvoice, type Uploaded } from './invoiceUpload';
import { dropCopy, keepCopy, keptCopy, loadItems, saveItems, sweepCopies } from './queueFiles';
import {
  canRetry,
  claimedBy,
  isFresh,
  isOpen,
  needsCopy,
  nextToSend,
  type QueueItem,
} from './queueItems';
import { currentMoment, ownerSince, userChanged, type Moment } from './queueOwner';

export type { QueueItem } from './queueItems';

export type Batch = { done: QueueItem[]; failed: QueueItem[] };

export type QueueState = {
  items: readonly QueueItem[];
  /** Files are still being copied into the queue. */
  adding: boolean;
  /** The API asked to wait until then (429). */
  pausedUntil: Date | null;
  /** Why the queue has stopped, with its files kept. It may be about to try again by itself. */
  stoppedBy: ApiError | null;
  /** How many invoices have been answered with an order since the app started. */
  answers: number;
  /** What `finishBatch` took off the list last. */
  lastBatch: Batch | null;
};

const EMPTY: QueueState = {
  items: [],
  adding: false,
  pausedUntil: null,
  stoppedBy: null,
  answers: 0,
  lastBatch: null,
};
const UNNAMED = 'Invoice.pdf';
/** When a 429 does not say how long to wait. */
const DEFAULT_PAUSE_MS = 60_000;
/** How often a file is sent while the server fails (5xx) before it is `failed`. */
const SERVER_TRIES = 3;
/** The same while the host says that the server is not up: about four minutes, enough to wake it. */
const WAKING_TRIES = 8;
/** After so many files in a row that failed that way, it is not the files. */
const FAILURES_TO_STOP = 2;
/** Without an answer: the first wait before the next try. It doubles up to the longest. */
const RECONNECT_MS = { first: 5_000, longest: 60_000 };
/** Refusals that would meet every other file too, and that waiting does not lift. */
const STOPS_ALL: readonly ErrorCode[] = ['unauthorized', 'consent_required', 'app_update_required'];

let state = EMPTY;
let loaded = false;
/** The signed-in user. Only their files are sent. */
let user: string | null = null;
/** The app's own screens are open (consent given), so uploading may go on. */
let open = false;
let working = false;
let sending: { id: string; controller: AbortController } | null = null;
/** The queue waits for this before it sends again. */
let wakeUp: ReturnType<typeof setTimeout> | null = null;
/** Stopped until `resume`. */
let halted = false;
let reconnects = 0;
/** The tries the server failed, by file, and the files in a row it failed for good. */
const serverTries = new Map<string, number>();
let failuresInARow = 0;
let adders = 0;
/** The copies being made: not on the list yet. */
const copying = new Set<string>();
const listeners = new Set<() => void>();

export const readQueue = (): QueueState => state;

export function subscribeQueue(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function change(next: Partial<QueueState>): void {
  const before = state;
  state = { ...state, ...next };
  if (state.items !== before.items) saveItems(state.items);
  listeners.forEach((listener) => listener());
}

/** Replaces the list, and deletes the copies nothing on it needs any more. */
function setItems(items: readonly QueueItem[], next: Partial<QueueState> = {}): void {
  const kept = new Set(items.filter(needsCopy).map(({ id }) => id));
  const dropped = state.items.filter((item) => needsCopy(item) && !kept.has(item.id));
  change({ ...next, items });
  dropped.forEach(({ id }) => dropCopy(id));
}

function patch(id: string, part: Partial<QueueItem>, next: Partial<QueueState> = {}): void {
  setItems(
    state.items.map((item) => (item.id === id ? { ...item, ...part } : item)),
    next,
  );
}

/** Reads what the last run of the app left, once; later calls only drop what has become too old. */
function load(): void {
  const now = Date.now();
  if (!loaded) {
    loaded = true;
    onlineManager.subscribe(connectionChanged);
    const items = loadItems(now);
    if (items.length > 0) change({ items });
    return;
  }
  const fresh = state.items.filter((item) => isFresh(item, now) || item.id === sending?.id);
  if (fresh.length < state.items.length) setItems(fresh);
}

/**
 * Deletes what is too old and every copy nothing needs, whoever is signed in, or nobody. For each
 * start of the app and each return to it. Files being copied or sent are left alone.
 */
export function sweepQueue(): void {
  load();
  sweepCopies([...state.items.filter(needsCopy).map(({ id }) => id), ...copying]);
}

/** Every file has its answer, and none is still coming. */
export const isFinished = ({ items, adding }: QueueState): boolean =>
  !adding && !items.some(isOpen);

/** Nothing is on its way to the API: all is answered, or the queue has stopped. */
export const isResting = (queue: QueueState): boolean =>
  isFinished(queue) || queue.pausedUntil !== null || queue.stoppedBy !== null;

/**
 * Adds files. Each is copied at once, so it no longer matters what becomes of the original; one
 * that cannot be used goes on the list as failed. Files added to a finished list start a new one,
 * unless that one has something to sum up first (`finishBatch`).
 *
 * `since`: when the user began to add them, for a caller that has waited for anything since. Once
 * that user has signed out, or another has taken over, nothing more is kept.
 *
 * Returns the files' items, in the same order; none when the user has gone.
 */
export async function enqueue(
  files: readonly { uri: string; name?: string }[],
  since: Moment = currentMoment(),
): Promise<QueueItem[]> {
  if (files.length === 0 || ownerSince(since) === null) return [];
  load();
  const toSumUp = state.items.some((item) => item.state === 'done');
  if (isFinished(state) && !toSumUp) setItems(state.items.filter(canRetry));
  adders += 1;
  change({ adding: true });
  const added: QueueItem[] = [];
  try {
    for (const file of files) {
      const id = randomUUID();
      copying.add(id);
      try {
        const taken = await take(id, file);
        const whose = ownerSince(since);
        if (whose === null) {
          dropCopy(id);
          return [];
        }
        const item = { ...taken, ...whose };
        setItems([...state.items, item]);
        added.push(item);
      } finally {
        copying.delete(id);
      }
    }
  } finally {
    adders -= 1;
    change({ adding: adders > 0 });
  }
  resume();
  return added;
}

async function take(id: string, { uri, name }: { uri: string; name?: string }): Promise<QueueItem> {
  const item: QueueItem = {
    id,
    name: name ?? UNNAMED,
    owner: null,
    addedAt: Date.now(),
    state: 'queued',
    duplicate: false,
    unansweredSince: null,
  };
  try {
    await keepCopy(item.id, uri);
    return item;
  } catch (error) {
    return { ...item, state: 'failed', error: toApiError(error) };
  }
}

/**
 * Uploads what is waiting, now that the app is open. Also for the return to the app, when a lost
 * connection may be back: only a pause the API asked for is kept to.
 */
export function start(): void {
  load();
  open = true;
  resume();
}

/** The user is there: whatever stopped the queue gets another chance. */
function resume(): void {
  failuresInARow = 0;
  goOn();
}

/** Ends a wait, unless the API asked for it and it is not over. */
function goOn(): void {
  if (state.pausedUntil !== null) {
    if (state.pausedUntil.getTime() > Date.now()) return;
    change({ pausedUntil: null });
  }
  stopWaiting();
  halted = false;
  void work();
}

/**
 * The connection is back: ends a wait for it, and only that one. A pause the API asked for stays,
 * and a server that fails is still tried less and less often.
 */
function connectionChanged(online: boolean): void {
  const { stoppedBy } = state;
  if (!online || (stoppedBy !== null && stoppedBy.code !== 'network')) return;
  // Also for a file being sent right now, if it still fails on the old connection.
  reconnects = 0;
  if (wakeUp !== null && stoppedBy !== null) goOn();
}

function stopWaiting(): void {
  if (wakeUp !== null) clearTimeout(wakeUp);
  wakeUp = null;
}

function wakeUpIn(ms: number): void {
  stopWaiting();
  wakeUp = setTimeout(() => {
    // Whatever the clock says: a timer may be a moment early.
    if (state.pausedUntil !== null) change({ pausedUntil: null });
    goOn();
  }, ms);
}

/** Sends one file after the other until none is left or something stops the queue. */
async function work(): Promise<void> {
  if (working) return;
  working = true;
  try {
    while (open && user !== null && !halted && wakeUp === null) {
      const item = nextToSend(state.items, user);
      if (item === undefined) return;
      await send(item, user);
    }
  } finally {
    working = false;
  }
}

async function send(item: QueueItem, sender: string): Promise<void> {
  const { id, unansweredSince } = item;
  const controller = new AbortController();
  sending = { id, controller };
  patch(id, { state: 'uploading', unansweredSince: unansweredSince ?? Date.now() });
  try {
    const pdf = keptCopy(id);
    if (pdf === null) throw new ApiError('file_unavailable', 0);
    const answer = await uploadInvoice(pdf, sender, controller.signal);
    if (!controller.signal.aborted) settle(id, answer, unansweredSince);
  } catch (error) {
    if (!controller.signal.aborted) refuse(id, toApiError(error), unansweredSince);
  } finally {
    sending = null;
  }
}

function settle(id: string, { invoiceId, orderId, duplicate }: Uploaded, since: number | null) {
  serverAnswered(id);
  patch(
    id,
    {
      state: 'done',
      invoiceId,
      ...(orderId === null ? {} : { orderId }),
      duplicate,
      unansweredSince: since,
    },
    { stoppedBy: null, answers: state.answers + (orderId === null ? 0 : 1) },
  );
}

/** `since`: when an earlier try of the file was left without an answer. */
function refuse(id: string, error: ApiError, since: number | null): void {
  if (error.code === 'network') {
    // Without an answer this try may have gone through, so its time is kept. A 401 (the token
    // cannot be renewed for the moment) is an answer.
    if (error.status !== 0) patch(id, { unansweredSince: since });
    tryAgainLater(id, error);
    return;
  }
  if (error.status >= 500) {
    failedByServer(id, error);
    return;
  }
  serverAnswered(id);
  if (error.code === 'rate_limited') {
    const { retryAfterSeconds } = error;
    const pause = retryAfterSeconds === undefined ? DEFAULT_PAUSE_MS : retryAfterSeconds * 1000;
    const pausedUntil = new Date(Date.now() + pause);
    patch(id, { state: 'queued', unansweredSince: since }, { pausedUntil, stoppedBy: null });
    wakeUpIn(pause);
  } else if (STOPS_ALL.includes(error.code)) {
    halted = true;
    patch(id, { state: 'queued', unansweredSince: since }, { stoppedBy: error });
  } else {
    patch(id, { state: 'failed', error, unansweredSince: since }, { stoppedBy: null });
  }
}

function serverAnswered(id: string): void {
  reconnects = 0;
  failuresInARow = 0;
  serverTries.delete(id);
}

function tryAgainLater(id: string, error: ApiError): void {
  patch(id, { state: 'queued' }, { stoppedBy: error });
  wakeUpIn(Math.min(RECONNECT_MS.first * 2 ** reconnects, RECONNECT_MS.longest));
  reconnects += 1;
}

/**
 * The server failed, perhaps only for a moment, perhaps because of this file, and perhaps after it
 * had saved the invoice: the time of the try is kept, as without an answer.
 */
function failedByServer(id: string, error: ApiError): void {
  const tries = (serverTries.get(id) ?? 0) + 1;
  if (tries < (isServerDown(error.status) ? WAKING_TRIES : SERVER_TRIES)) {
    serverTries.set(id, tries);
    tryAgainLater(id, error);
    return;
  }
  serverTries.delete(id);
  reconnects = 0;
  failuresInARow += 1;
  const othersWait = state.items.some((item) => item.id !== id && isOpen(item));
  halted = failuresInARow >= FAILURES_TO_STOP && othersWait;
  patch(id, { state: 'failed', error }, { stoppedBy: halted ? error : null });
}

/** Takes a file off the list, and stops it when it is being sent. */
export function cancel(id: string): void {
  if (sending?.id === id) sending.controller.abort();
  setItems(state.items.filter((item) => item.id !== id));
}

/** Sends a failed file again, when that can help. */
export function retry(id: string): void {
  const item = state.items.find((each) => each.id === id);
  if (item === undefined || !canRetry(item)) return;
  patch(id, { state: 'queued', error: undefined });
  resume();
}

/** Goes on with everything: the failed files that can be sent again, and those that wait. */
export function retryAll(): void {
  setItems(
    state.items.map((item) =>
      canRetry(item) ? { ...item, state: 'queued', error: undefined } : item,
    ),
  );
  resume();
}

/** Takes the finished files off the list, as `lastBatch`, for the screen that sums them up. */
export function finishBatch(): void {
  const done = state.items.filter((item) => item.state === 'done');
  const failed = state.items.filter((item) => item.state === 'failed');
  setItems(
    state.items.filter((item) => item.state !== 'done'),
    { lastBatch: { done, failed } },
  );
}

/** `userId` is signed in: the files of anybody else are deleted, those without an owner theirs. */
export function claimQueue(userId: string): void {
  load();
  if (user === userId) return;
  if (user !== null) forgetRun();
  user = userId;
  userChanged(userId);
  setItems(claimedBy(state.items, userId));
  void work();
}

/** The user signed out: nothing of theirs stays on the phone. */
export function releaseQueue(): void {
  load();
  forgetRun();
  userChanged(null, true);
  setItems([]);
}

/** The session ended by itself: the files wait for the same user, or go when another signs in. */
export function suspendQueue(): void {
  const id = sending?.id;
  forgetRun();
  userChanged(null);
  if (id !== undefined) patch(id, { state: 'queued' });
}

/** Stops everything that was going on for the last user. */
function forgetRun(): void {
  sending?.controller.abort();
  stopWaiting();
  user = null;
  open = false;
  halted = false;
  reconnects = 0;
  failuresInARow = 0;
  serverTries.clear();
  change({ pausedUntil: null, stoppedBy: null, lastBatch: null });
}

export type UploadQueue = QueueState & {
  start: typeof start;
  cancel: typeof cancel;
  retry: typeof retry;
};

export function useUploadQueue(): UploadQueue {
  const queue = useSyncExternalStore(subscribeQueue, readQueue);
  return useMemo(() => ({ ...queue, start, cancel, retry }), [queue]);
}
