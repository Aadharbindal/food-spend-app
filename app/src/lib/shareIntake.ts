/**
 * Invoices shared to the app from another one (spec 7.5). This is the only file that knows
 * `expo-sharing`'s receiving half, which is still marked experimental.
 *
 * Android's share sheet opens the app with an intent; expo-sharing keeps it, and copies its files
 * into the app's cache when asked for them. They go into the upload queue at once, and the share is
 * cleared, copies and all, whatever became of it.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  clearSharedPayloads,
  getResolvedSharedPayloadsAsync,
  getSharedPayloads,
} from 'expo-sharing';
import { z } from 'zod';

import { contentHash } from './queueFiles';
import { enqueue } from './uploadQueue';

/** What the last share brought, until a screen has shown it. */
export type ShareNews = {
  /** Files that went into the queue; one that cannot be used is on its list as failed. */
  added: number;
  /** Files left out: shared before, or a share from before that can no longer be opened. */
  skipped: number;
};

/** The link expo-sharing turns a share into. */
const SHARE_LINK = /^thaali:\/\/expo-sharing(?:[/?#]|$)/;
/**
 * The files shared last, as SHA-256 of their content and nothing else. It outlives a sign-out:
 * Android can hand over an old share again, which must not go to the next user.
 */
const SHARED_KEY = 'shared-files';
/** Several shares of a hundred files. */
const REMEMBERED = 500;
const hashesSchema = z.array(z.string());

const payloadsSchema = z.array(
  z.object({ contentUri: z.string().nullable(), originalName: z.string().nullable() }),
);

let news: ShareNews | null = null;
let taking: Promise<void> | null = null;
let isNew = false;
const listeners = new Set<() => void>();

export const readShareNews = (): ShareNews | null => news;

export function subscribeShareNews(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function tell(next: ShareNews | null): void {
  news = next;
  listeners.forEach((listener) => listener());
}

export const clearShareNews = (): void => tell(null);

export function isShareLink(link: string): boolean {
  return SHARE_LINK.test(link);
}

/**
 * A share has just come in while the app was running, so it is taken even if its files were shared
 * before. Without this it may be an old one: Android makes the activity again from the intent it
 * was first opened with, for instance after it closed the app to free memory.
 */
export function expectNewShare(): void {
  isNew = true;
}

/** Puts what was shared, if anything, into the upload queue, and empties its cache. Never throws. */
export function takeShare(): Promise<void> {
  taking ??= takeAll().finally(() => {
    taking = null;
  });
  return taking;
}

async function takeAll(): Promise<void> {
  let last: string | null = null;
  // Another share can come in while one is being copied. One that cannot be cleared is left.
  for (let share = waitingShare(); share !== null && share !== last; share = waitingShare()) {
    const brought = await takeOne().catch((): ShareNews => ({ added: 0, skipped: 0 }));
    if (waitingShare() === share) clear();
    tell(brought);
    last = share;
  }
  isNew = false;
  // Copies of a share the app was closed in the middle of: expo-sharing itself only deletes them
  // when it makes new ones.
  if (last === null) clear();
}

function clear(): void {
  try {
    clearSharedPayloads();
  } catch {
    // Tried again on the next return to the app.
  }
}

/** The addresses of what was shared, as one text; null when there is no share. */
function waitingShare(): string | null {
  try {
    const payloads = getSharedPayloads();
    return payloads.length === 0 ? null : JSON.stringify(payloads.map(({ value }) => value));
  } catch {
    return null;
  }
}

async function takeOne(): Promise<ShareNews> {
  const takeAnyway = isNew;
  isNew = false;
  const payloads = payloadsSchema.parse(await getResolvedSharedPayloadsAsync());
  const before = await sharedBefore();
  const files: { uri: string; name?: string }[] = [];
  const hashes: string[] = [];
  let skipped = 0;
  for (const { contentUri, originalName } of payloads) {
    if (!contentUri?.startsWith('file:')) continue;
    const hash = await contentHash(contentUri);
    if (hash !== null) hashes.push(hash);
    // Without its content an old share cannot be told from a new one, unless there was none.
    const known = hash === null ? before.length > 0 : before.includes(hash);
    if (known && !takeAnyway) skipped += 1;
    else files.push({ uri: contentUri, name: originalName ?? undefined });
  }
  // Before they are queued: if the app is closed in between, they can be chosen by hand, while the
  // other way round they could come back for the next user.
  await remember(before, hashes);
  if (files.length > 0) await enqueue(files);
  return { added: files.length, skipped };
}

async function sharedBefore(): Promise<string[]> {
  try {
    return hashesSchema.parse(JSON.parse((await AsyncStorage.getItem(SHARED_KEY)) ?? '[]'));
  } catch {
    return [];
  }
}

/** Puts `hashes` last, and forgets the oldest; a share is remembered whole, however large. */
async function remember(before: string[], hashes: string[]): Promise<void> {
  if (hashes.length === 0) return;
  const latest = new Set(hashes);
  const all = [...before.filter((hash) => !latest.has(hash)), ...latest];
  const kept = all.slice(-Math.max(REMEMBERED, latest.size));
  // Without room for it the files are taken all the same: they were shared just now.
  await AsyncStorage.setItem(SHARED_KEY, JSON.stringify(kept)).catch(() => undefined);
}
