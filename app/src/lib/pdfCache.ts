/**
 * The original invoice PDF on this phone (spec 7.8): fetched from the API into the app's cache and
 * handed to a PDF viewer through a content URI. The copy lives only while the viewer reads it: it
 * is deleted on every start and every return to the app.
 */
import { randomUUID } from 'expo-crypto';
import { Directory, File, Paths } from 'expo-file-system';
import { startActivityAsync } from 'expo-intent-launcher';
import { AppState } from 'react-native';

import { apiFetchBytes } from './api';
import { onForeground } from './foreground';

const VIEW_ACTION = 'android.intent.action.VIEW';
/** `Intent.FLAG_GRANT_READ_URI_PERMISSION`: the viewer may read this file, and only this one. */
const GRANT_READ = 1;

/** No app on the phone opens a PDF. */
export class NoPdfViewer extends Error {
  override readonly name = 'NoPdfViewer';
}

const cacheFolder = () => new Directory(Paths.cache, 'original-pdf');

/**
 * Opens an invoice's original PDF, and resolves when the viewer is closed: to true, or to false
 * when it was not opened after all. `stillWanted` is asked once the file has arrived: the user may
 * have left the screen meanwhile, or signed out.
 */
export async function openOriginalPdf(
  invoiceId: string,
  stillWanted: () => boolean = () => true,
): Promise<boolean> {
  const bytes = await apiFetchBytes(`/v1/invoices/${invoiceId}/pdf`);
  // Android starts no activity for an app in the background, so the copy would only lie around.
  if (!stillWanted() || AppState.currentState !== 'active') return false;

  // A folder of its own per opening, so that the viewer's title is a plain name.
  const folder = new Directory(cacheFolder(), randomUUID());
  try {
    folder.create({ intermediates: true });
    const file = new File(folder, 'invoice.pdf');
    await file.write(bytes);
    await startActivityAsync(VIEW_ACTION, {
      data: file.contentUri,
      type: 'application/pdf',
      flags: GRANT_READ,
    });
    return true;
  } catch (error) {
    // Only this copy, whole or in part: a viewer may still be reading another.
    dropFolder(folder);
    throw isNoViewer(error) ? new NoPdfViewer() : error;
  }
}

/** Android's own exception: expo-intent-launcher gives it no code, only its name in the message. */
function isNoViewer(error: unknown): boolean {
  return error instanceof Error && error.message.includes('ActivityNotFoundException');
}

/** A copy that cannot be deleted now is tried again on the next return to the app. */
function dropFolder(folder: Directory): void {
  try {
    if (folder.exists) folder.delete();
  } catch {
    // See above.
  }
}

export function clearPdfCache(): void {
  dropFolder(cacheFolder());
}

/** Clears the cache now and on every return to the foreground. Returns how to stop. */
export function keepPdfCacheClear(): () => void {
  clearPdfCache();
  return onForeground(clearPdfCache);
}
