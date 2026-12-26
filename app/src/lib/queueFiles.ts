/**
 * The upload queue on the phone: a copy of each PDF under a random name and one record of the
 * list, in the app's own storage, which no other app can read and which stays out of Android's
 * backup and of a move to a new phone (app.config.ts). Not in its cache, which Android may empty at
 * any time.
 */
import { CryptoDigestAlgorithm, digest } from 'expo-crypto';
import { Directory, File, FileMode, Paths } from 'expo-file-system';

import { ApiError } from './errors';
import { afterRestart, isFresh, itemsSchema, needsCopy, type QueueItem } from './queueItems';

/** The API's own limit (`MAX_PDF_BYTES`), checked here so that nothing is sent in vain. */
export const MAX_PDF_BYTES = 5 * 1024 * 1024;
const PDF_MAGIC = '%PDF-';

const folder = () => new Directory(Paths.document, 'upload-queue');
const record = () => new File(folder(), 'queue.json');
const copyOf = (id: string) => new File(folder(), `${id}.pdf`);

/** Copies the file at `uri` into the queue. Throws an `ApiError` that says why it cannot be. */
export async function keepCopy(id: string, uri: string): Promise<void> {
  const source = new File(uri);
  const size = sizeOf(source);
  if (size > MAX_PDF_BYTES) throw new ApiError('file_too_large', 0);
  if (size > Paths.availableDiskSpace) throw new ApiError('storage_full', 0);
  const copy = copyOf(id);
  try {
    folder().create({ intermediates: true, idempotent: true });
    await source.copy(copy);
    // Again on the copy: the app that shared the file need not have known its size.
    if (copy.size > MAX_PDF_BYTES) throw new ApiError('file_too_large', 0);
    if (!(await startsAsPdf(copy))) throw new ApiError('not_a_pdf', 0);
  } catch (error) {
    dropCopy(id);
    if (error instanceof ApiError) throw error;
    const full = Paths.availableDiskSpace < MAX_PDF_BYTES;
    throw new ApiError(full ? 'storage_full' : 'file_unavailable', 0);
  }
}

/** 0 when it is not known, or the file is gone: then copying it tells. */
function sizeOf(file: File): number {
  try {
    return file.size;
  } catch {
    return 0;
  }
}

async function startsAsPdf(file: File): Promise<boolean> {
  return String.fromCharCode(...(await firstBytes(file, PDF_MAGIC.length))) === PDF_MAGIC;
}

async function firstBytes(file: File, length: number) {
  const handle = file.open(FileMode.ReadOnly);
  try {
    return await handle.readBytes(length);
  } finally {
    handle.close();
  }
}

/**
 * The SHA-256 of a file's content, or null when it cannot be read. Of a file too large to be
 * uploaded only the start counts, so that a film is not read into memory.
 */
export async function contentHash(uri: string): Promise<string | null> {
  try {
    const content = await firstBytes(new File(uri), MAX_PDF_BYTES + 1);
    const hash = new Uint8Array(await digest(CryptoDigestAlgorithm.SHA256, content));
    return Array.from(hash, (byte) => byte.toString(16).padStart(2, '0')).join('');
  } catch {
    return null;
  }
}

/** The copy to send, or null when it is gone. */
export function keptCopy(id: string): File | null {
  const copy = copyOf(id);
  return copy.exists ? copy : null;
}

export function dropCopy(id: string): void {
  drop(copyOf(id));
}

/** What cannot be deleted now is swept on the next start. */
function drop(file: File | Directory): void {
  try {
    if (file.exists) file.delete();
  } catch {
    // See above.
  }
}

/**
 * Writes the list. A phone without room for it goes on with the list in memory. The old record
 * stays whole until the new one is.
 */
export function saveItems(items: readonly QueueItem[]): void {
  try {
    folder().create({ intermediates: true, idempotent: true });
    const next = new File(folder(), 'queue.next.json');
    next.writeSync(JSON.stringify(items.map(toRecord)));
    next.moveSync(record(), { overwrite: true });
  } catch {
    // See above.
  }
}

/** An `Error` turns into `{}` in JSON, so its parts are named. */
function toRecord({ error, ...item }: QueueItem) {
  if (error === undefined) return item;
  const { code, status, requestId } = error;
  return { ...item, error: { code, status, requestId } };
}

/** The list as the app left it, without what is too old, and no copy that is not on it. */
export function loadItems(now: number): QueueItem[] {
  const items = afterRestart(readRecord().filter((item) => isFresh(item, now)));
  sweepCopies(items.filter(needsCopy).map(({ id }) => id));
  return items;
}

function readRecord(): QueueItem[] {
  try {
    return itemsSchema.parse(JSON.parse(record().textSync()));
  } catch {
    // None yet, or from another version of the app.
    return [];
  }
}

/** Deletes every file of the queue but its record and the copies of `ids`. */
export function sweepCopies(ids: readonly string[]): void {
  try {
    const wanted = new Set(ids.map((id) => copyOf(id).name));
    if (!folder().exists) return;
    folder()
      .list()
      .filter(({ name }) => name !== record().name && !wanted.has(name))
      .forEach(drop);
  } catch {
    // Tried again on the next start.
  }
}
