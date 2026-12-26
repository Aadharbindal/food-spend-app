/**
 * "Export my data": everything the account holds, as one file for the share menu. The file is in
 * the app's private cache. It outlives the menu, because the app that got it may still be reading:
 * it goes at the next start, on a return to the app once it is 10 minutes old, when a new export
 * replaces it, and at once when the user leaves (the privacy notice says the same).
 */
import { File, type Directory } from 'expo-file-system';
import { shareAsync } from 'expo-sharing';

import { apiDownload } from '@/lib/api';
import { cacheFolder, dropFolder } from '@/lib/cacheFolder';
import { downloadTo } from '@/lib/download';
import { onForeground, untilForeground } from '@/lib/foreground';

const copies = cacheFolder('data-export');
/** The name the share menu shows and other apps get: nothing about the user. */
const FILE_NAME = 'spendish-data.json';
const KEEP_SHARED_MS = 10 * 60 * 1000;

/** The export under way: one at a time. */
let running: AbortController | null = null;
/** The file that was given to the share menu last, and when. */
let shared: { at: number } | null = null;

/** Fetches the file and opens the share menu; done when that closes, or at once if cancelled. */
export async function exportMyData(): Promise<void> {
  if (running !== null) return;
  const controller = new AbortController();
  running = controller;
  const { signal } = controller;
  let folder: Directory | null = null;
  let handedOver: typeof shared = null;
  try {
    clearCopies();
    folder = copies.make();
    const file = new File(folder, FILE_NAME);
    await apiDownload('/v1/me/export', downloadTo(file.uri), signal);
    // Android opens no menu for an app in the background. Few exports are allowed a day, so this
    // one waits for the user to come back.
    await untilForeground();
    if (signal.aborted) return;
    handedOver = { at: Date.now() };
    shared = handedOver;
    await shareAsync(file.uri, { mimeType: 'application/json', dialogTitle: 'Export my data' });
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

/** Ends the export under way, if any. A file that was shared already stays for its reader. */
export function cancelExport(): void {
  running?.abort();
  running = null;
}

/** Ends the export and deletes every file of it: the user leaves this phone. */
export function forgetExport(): void {
  cancelExport();
  clearCopies();
}

/**
 * Deletes old files now and on every return to the app, but not one still being fetched or shared
 * a moment ago. Returns how to stop.
 */
export function keepExportsClear(): () => void {
  clearCopies();
  return onForeground(() => {
    const fetching = running !== null && shared === null;
    // An age below zero: the phone's clock was set back, so the real one is not known.
    const age = shared === null ? Infinity : Date.now() - shared.at;
    if (fetching || (age >= 0 && age < KEEP_SHARED_MS)) return;
    clearCopies();
  });
}
