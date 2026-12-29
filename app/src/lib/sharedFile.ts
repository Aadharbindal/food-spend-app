/**
 * A file the app makes for the share menu. It is in the app's private cache and outlives the menu,
 * because the app that got it may still be reading: it goes at the next start, on a return to the
 * app once it is 10 minutes old, when the next one replaces it, and at once when the user leaves
 * (the privacy notice says the same of the export).
 */
import { File, type Directory } from 'expo-file-system';
import { shareAsync } from 'expo-sharing';

import { cacheFolder, dropFolder } from './cacheFolder';
import { onForeground, untilForeground } from './foreground';

const copies = cacheFolder('data-export');
const KEEP_SHARED_MS = 10 * 60 * 1000;

/** The file being made: one at a time. */
let running: AbortController | null = null;
/** The file that was given to the share menu last, and when. */
let shared: { at: number } | null = null;

export type FileToShare = {
  /** The share menu shows it and other apps get it: nothing about the user. */
  name: string;
  mimeType: string;
  /** Over the share menu, on the phones that show one. */
  title: string;
  write: (file: File, signal: AbortSignal) => Promise<void>;
};

/** Makes the file and opens the share menu; done when that closes, or at once if cancelled. */
export async function shareFile({ name, mimeType, title, write }: FileToShare): Promise<void> {
  if (running !== null) return;
  const controller = new AbortController();
  running = controller;
  const { signal } = controller;
  let folder: Directory | null = null;
  let handedOver: typeof shared = null;
  try {
    clearCopies();
    folder = copies.make();
    const file = new File(folder, name);
    await write(file, signal);
    // Android opens no menu for an app in the background, so the file waits for the user.
    await untilForeground();
    if (signal.aborted) return;
    handedOver = { at: Date.now() };
    shared = handedOver;
    await shareAsync(file.uri, { mimeType, dialogTitle: title });
  } catch (error) {
    // No menu opened, so nobody got the file.
    if (shared === handedOver) shared = null;
    handedOver = null;
    if (!signal.aborted) throw error;
  } finally {
    if (folder !== null && handedOver === null) dropFolder(folder);
    if (running === controller) running = null;
  }
}

function clearCopies(): void {
  shared = null;
  copies.clear();
}

/** Stops the file being made, if any. A file that was shared already stays for its reader. */
export function cancelSharing(): void {
  running?.abort();
  running = null;
}

/** Stops, and deletes every file made: the user leaves this phone. */
export function forgetSharedFiles(): void {
  cancelSharing();
  clearCopies();
}

/**
 * Deletes old files now and on every return to the app, but not one still being made or shared
 * a moment ago. Returns how to stop.
 */
export function keepSharedFilesClear(): () => void {
  clearCopies();
  return onForeground(() => {
    const making = running !== null && shared === null;
    // An age below zero: the phone's clock was set back, so the real one is not known.
    const age = shared === null ? Infinity : Date.now() - shared.at;
    if (making || (age >= 0 && age < KEEP_SHARED_MS)) return;
    clearCopies();
  });
}
