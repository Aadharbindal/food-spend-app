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
import { isNoNews, NO_NEWS, withNews, withoutNews, type ShareNews } from './shareNews';
import { storedUserId } from './supabase';
import { enqueue } from './uploadQueue';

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

/** What shares brought, until a screen has told it. */
type News = {
  value: ShareNews;
  /** The same without the known files, for anybody but `knownTo`. */
  others: ShareNews | null;
  /**
   * Whose session was on the phone when the known files came in. Android may have handed them over
   * by itself, so nobody else is told of them.
   */
  knownTo: string | null;
  since: Moment;
};
let news: News | null = null;
let taking: Promise<void> | null = null;
/** Since when a share waits that came in while the app was running. */
let announced: Moment | null = null;
const listeners = new Set<() => void>();

/** Null also for the news of a user who has gone. */
export function readShareNews(): ShareNews | null {
  if (news === null) return null;
  const whose = ownerSince(news.since);
  if (whose === null) return null;
  return whose.owner !== null && whose.owner === news.knownTo ? news.value : news.others;
}

export function subscribeShareNews(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const changed = (): void => listeners.forEach((listener) => listener());

function setNews(value: ShareNews, knownTo: string | null, since: Moment): void {
  const others = { ...value, known: 0 };
  news = isNoNews(value)
    ? null
    : { value, others: isNoNews(others) ? null : others, knownTo, since };
  changed();
}

/**
 * Adds to what no screen has told yet, so that nothing left out goes untold. `userId`: whose
 * session is on the phone; with nobody's, known files are not told of. A count is negative for
 * files that were left out before and have been taken after all.
 */
function tell(brought: ShareNews, userId: string | null, since: Moment): void {
  if (isNoNews(brought)) return;
  const before = news !== null && ownerSince(news.since) !== null ? news : null;
  const sum = withNews(before?.value ?? NO_NEWS, brought);
  // What was known to somebody else goes, and so does what is known to nobody.
  const known = before?.knownTo === userId ? sum.known : Math.max(0, brought.known);
  setNews({ ...sum, known: userId === null ? 0 : known }, userId, since);
}

/** Forgets what a screen has told; what came in since then stays. */
export function forgetShareNews(told: ShareNews | null): void {
  if (news === null || told === null) return;
  setNews(withoutNews(news.value, told), news.knownTo, news.since);
}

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
type Run = { taken: { hash: string; since: Moment }[]; known: Set<string> };

async function takeAll(): Promise<void> {
  const start = currentMoment();
  const run: Run = { taken: [], known: new Set() };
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
    // From the phone: at a cold start the session is not restored yet.
    // Not waited for here: until expo-sharing is asked for the files, a newer share replaces them.
    const stored = storedUserId().catch(() => null);
    const brought = await takeOne(since, stored, isNew, run).catch(() => UNUSABLE);
    if (announced === null && waitingShare() === share) clear();
    tell(brought, await stored, since);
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

/** Null when expo-sharing cannot read the share, or gives something unknown. */
async function readShare(): Promise<z.infer<typeof payloadsSchema> | null> {
  try {
    return payloadsSchema.parse(await getResolvedSharedPayloadsAsync());
  } catch {
    return null;
  }
}

const UNUSABLE: ShareNews = { ...NO_NEWS, unusable: 1 };

/** `isNew`: just shared, so taken even if its files are known. */
async function takeOne(
  since: Moment,
  stored: Promise<string | null>,
  isNew: boolean,
  run: Run,
): Promise<ShareNews> {
  const { length: count } = getSharedPayloads();
  const payloads = await readShare();
  const before = await readList(SHARED_KEY, hashesSchema);
  // Without its content an old share cannot be told from a new one, unless there was none.
  const maybeOld = !isNew && before.length > 0;
  if (payloads === null) return maybeOld ? { ...NO_NEWS, unreadable: count } : UNUSABLE;
  const shared = payloads.flatMap(({ contentUri, originalName }) =>
    contentUri?.startsWith('file:') ? [{ uri: contentUri, name: originalName ?? undefined }] : [],
  );
  if (shared.length === 0) return UNUSABLE;

  const unsaved = await readList(UNSAVED_KEY, unsavedSchema);
  const userId = await stored;
  const isUnsaved = (hash: string) =>
    unsaved.some((one) => one.hash === hash && one.userId === userId);
  const files: { uri: string; name: string | undefined; hash: string | null }[] = [];
  const hashes: string[] = [];
  let known = 0;
  let unreadable = 0;
  for (const file of shared) {
    const hash = await contentHash(file.uri);
    if (hash !== null) hashes.push(hash);
    // The same share, announced only after it was found.
    if (run.taken.some((one) => one.hash === hash && ownerSince(one.since) !== null)) continue;
    if (hash === null && maybeOld) {
      unreadable += 1;
      continue;
    }
    if (hash !== null && before.includes(hash) && !isUnsaved(hash) && !isNew) {
      known += 1;
      run.known.add(hash);
      continue;
    }
    // Left out a moment ago, before the share was announced as new.
    if (hash !== null && run.known.delete(hash)) known -= 1;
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
  return { ...NO_NEWS, added: items.length, known, unreadable };
}

/**
 * For a sign-out: the list names users, so none of it stays on the phone. The hashes in
 * `SHARED_KEY` do stay, and keep those files from the next user.
 */
export function forgetUnsaved(): void {
  void changeUnsaved(() => []);
}

/**
 * `userId` is signed in: what the list holds of anybody else goes, as in the queue, and the screens
 * read the news again, as what they may tell depends on who that is.
 */
export function claimShares(userId: string): void {
  changed();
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
