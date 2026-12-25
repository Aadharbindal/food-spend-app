import { File } from 'expo-file-system';
import { createDownloadResumable } from 'expo-file-system/legacy';

import type { Transport } from './api';
import { ApiError } from './errors';

/** What Android says when a write finds no room. */
const NO_SPACE = /ENOSPC|No space left/;

/**
 * Sends a request and writes the body straight into a file, so that it is never whole in memory.
 * The body of a failure is read back into the response, for `api` to say what it was.
 *
 * The legacy API: the new one gives no status, headers or body for a failed request, and the legacy
 * `downloadAsync` never settles when the connection drops half way.
 */
export function downloadTo(fileUri: string): Transport {
  return async (url, { headers, signal }) => {
    const plain: Record<string, string> = {};
    headers.forEach((value, name) => (plain[name] = value));
    const download = createDownloadResumable(url, fileUri, { headers: plain });
    const cancel = () => void download.cancelAsync().catch(() => undefined);
    if (signal.aborted) throw new Error('cancelled');
    signal.addEventListener('abort', cancel);
    try {
      const result = await download.downloadAsync();
      // A cancelled download has no result.
      if (!result) throw new Error('cancelled');
      const { status } = result;
      const body = status >= 200 && status < 300 ? null : await new File(fileUri).text();
      return new Response(body, { status, headers: result.headers });
    } catch (error) {
      throw NO_SPACE.test(String(error)) ? new ApiError('storage_full', 0) : error;
    } finally {
      signal.removeEventListener('abort', cancel);
    }
  };
}
