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
import { currentMoment, ownerSince, type Moment } from './queueOwner';
import { storedUserId } from './supabase';
import { enqueue } from './uploadQueue';

/** What the last share brought, until a screen has shown it. */
export type ShareNews = {
  /** Files that went into the queue; one that cannot be used is on its list as failed. */
  added: number;
  /** Files left out: shared before, or a share from before that can no longer be opened. */
  skipped: number;
  /** Shares without any file in them, or that could not be read. */
  unusable: number;
};

/** The link expo-sharing turns a share into. */
const SHARE_LINK = /^spendish:\/\/expo-sharing(?:[/?#]|$)/;
/**
 * The files shared last, as SHA-256 of their content and nothing else. It outlives a sign-out:
 * Android can hand over an old share again, which must not go to the next user.
 */
const SHARED_KEY = 'shared-files';
/** Several shares of a hundred files. */
const REMEMBERED = 500;
/**
 * Those of them that did not fit on the phone, so they were never added: they are taken when the
 * same user shares them again. For anyone else they stay known.
 */
export const UNSAVED_KEY = 'shared-files-unsaved';
const hashesSchema = z.array(z.string());
const unsavedSchema = z.array(z.object({ hash: z.string(), userId: z.string() }));
type Unsaved = z.infer<typeof unsavedSchema>[number];

const payloadsSchema = z.array(
  z.object({ contentUri: z.string().nullable(), originalName: z.string().nullable() }),
);

let news: { value: ShareNews; since: Moment } | null = null;
let taking: Promise<void> | null = null;
/** Since when a share waits that came in while the app was running. */
let announced: Moment | null = null;
const listeners = new Set<() => void>();

/** Null also for the news of a user who has gone. */
export const readShareNews = (): ShareNews | null =>
  news !== null && ownerSince(news.since) !== null ? news.value : null;

export function subscribeShareNews(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function setNews(next: typeof news): void {
  news = next;
  listeners.forEach((listener) => listener());
}

/**
 * Adds to what no screen has shown yet, so that nothing left out goes untold. `skipped` is negative
 * for files that were left out before and have been taken after all.
 */
function tell({ added, skipped, unusable }: ShareNews, since: Moment): void {
  if (added === 0 && skipped === 0 && unusable === 0) return;
  const before = readShareNews();
  const value = {
    added: added + (before?.added ?? 0),
    skipped: Math.max(0, skipped + (before?.skipped ?? 0)),
    unusable: unusable + (before?.unusable ?? 0),
  };
  setNews({ value, since });
}

export const clearShareNews = (): void => setNews(null);

export function isShareLink(link: string): boolean {
  return SHARE_LINK.test(link);
}

/**
 * A share has just come in while the app was running, so it is taken even if its files were shared
 * before. Without this it may be an old one: Android makes the activity again from the intent it
 * was first opened with, for instance after it closed the app to free memory.
 */
export function expectNewShare(): void {
  announced = currentMoment();
}

/** Puts what was shared, if anything, into the upload queue, and empties its cache. Never throws. */
export function takeShare(): Promise<void> {
  taking ??= takeAll().finally(() => {
    taking = null;
  });
  return taking;
}

/** What one run of `takeAll` has done so far, by the files' hashes. */
type Run = { taken: { hash: string; since: Moment }[]; skipped: Set<string> };

async function takeAll(): Promise<void> {
  const start = currentMoment();
  const run: Run = { taken: [], skipped: new Set() };
  let last: string | null = null;
  // Another share can come in while one is being copied, also from the same address. One that
  // cannot be cleared is left.
  for (
    let share = waitingShare();
    share !== null && (announced !== null || share !== last);
    share = waitingShare()
  ) {
    const isNew = announced !== null;
    const since = announced ?? start;
    announced = null;
    const brought = await takeOne(since, isNew, run).catch((): ShareNews => ({
      added: 0,
      skipped: 0,
      unusable: 1,
    }));
    if (announced === null && waitingShare() === share) clear();
    tell(brought, since);
    last = share;
  }
  announced = null;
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

/** `isNew`: just shared, so taken even if its files are known. */
async function takeOne(since: Moment, isNew: boolean, run: Run): Promise<ShareNews> {
  const payloads = payloadsSchema.parse(await getResolvedSharedPayloadsAsync());
  const shared = payloads.flatMap(({ contentUri, originalName }) =>
    contentUri?.startsWith('file:') ? [{ uri: contentUri, name: originalName ?? undefined }] : [],
  );
  if (shared.length === 0) return { added: 0, skipped: 0, unusable: 1 };

  const before = await readList(SHARED_KEY, hashesSchema);
  const unsaved = await readList(UNSAVED_KEY, unsavedSchema);
  // From the phone: at a cold start the session is not restored yet.
  const userId = await storedUserId().catch(() => null);
  const isUnsaved = (hash: string) =>
    unsaved.some((one) => one.hash === hash && one.userId === userId);
  const files: { uri: string; name: string | undefined; hash: string | null }[] = [];
  const hashes: string[] = [];
  let skipped = 0;
  for (const file of shared) {
    const hash = await contentHash(file.uri);
    if (hash !== null) hashes.push(hash);
    // The same share, announced only after it was found.
    if (run.taken.some((one) => one.hash === hash && ownerSince(one.since) !== null)) continue;
    // Without its content an old share cannot be told from a new one, unless there was none.
    const known = hash === null ? before.length > 0 : before.includes(hash) && !isUnsaved(hash);
    if (known && !isNew) {
      skipped += 1;
      if (hash !== null) run.skipped.add(hash);
      continue;
    }
    // Left out a moment ago, before the share was announced as new.
    if (hash !== null && run.skipped.delete(hash)) skipped -= 1;
    files.push({ ...file, hash });
  }
  // Before they are queued: if the app is closed in between, they can be chosen by hand, while the
  // other way round they could come back for the next user. For the same reason also when the user
  // has gone meanwhile and nothing is queued.
  await remember(before, hashes);
  const items = await enqueue(files, since);

  const noRoom: Unsaved[] = [];
  items.forEach(({ error, owner }, index) => {
    const hash = files[index]?.hash;
    if (hash === null || hash === undefined) return;
    if (error?.code !== 'storage_full') run.taken.push({ hash, since });
    else {
      // Before the restored session is claimed, the file has no owner yet.
      const whose = owner ?? userId;
      if (whose !== null) noRoom.push({ hash, userId: whose });
    }
  });
  await changeUnsaved((list) => {
    const now = ownerSince(since);
    // Signed out, or another user has taken over: what the list then says stays.
    if (now === null) return list;
    const others = list.filter(({ hash }) => !hashes.includes(hash));
    const mine = noRoom.filter(({ userId: whose }) => now.owner === null || now.owner === whose);
    return [...others, ...mine].slice(-REMEMBERED);
  });
  return { added: items.length, skipped, unusable: 0 };
}

/**
 * For a sign-out: the list names users, so none of it stays on the phone. The hashes in
 * `SHARED_KEY` do stay, and keep those files from the next user.
 */
export function forgetUnsaved(): void {
  void changeUnsaved(() => []);
}

/** `userId` is signed in: what the list holds of anybody else goes, as in the queue. */
export function keepUnsavedOf(userId: string): void {
  void changeUnsaved((list) => list.filter((one) => one.userId === userId));
}

let changing: Promise<void> = Promise.resolve();

/** One change after the other, each on what the last one wrote, so that none undoes another. */
function changeUnsaved(change: (list: Unsaved[]) => Unsaved[]): Promise<void> {
  changing = changing.then(async () => {
    const before = await readList(UNSAVED_KEY, unsavedSchema);
    const after = change(before);
    if (after.length > 0) await writeList(UNSAVED_KEY, after);
    // Also one that could not be read.
    else await AsyncStorage.removeItem(UNSAVED_KEY).catch(() => undefined);
  });
  return changing;
}

async function readList<Entry>(key: string, schema: z.ZodType<Entry[]>): Promise<Entry[]> {
  try {
    return schema.parse(JSON.parse((await AsyncStorage.getItem(key)) ?? '[]'));
  } catch {
    return [];
  }
}

/** Without room for them the files are taken all the same: they were shared just now. */
async function writeList(key: string, list: unknown[]): Promise<void> {
  await AsyncStorage.setItem(key, JSON.stringify(list)).catch(() => undefined);
}

/** Puts `hashes` last, and forgets the oldest; a share is remembered whole, however large. */
async function remember(before: string[], hashes: string[]): Promise<void> {
  if (hashes.length === 0) return;
  const latest = new Set(hashes);
  const all = [...before.filter((hash) => !latest.has(hash)), ...latest];
  await writeList(SHARED_KEY, all.slice(-Math.max(REMEMBERED, latest.size)));
}
