/**
 * The notice the user accepted before signing in, kept on the phone until the API has recorded it
 * (spec 7.4). It holds the notice's version and hash only: nothing about the user.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';
import { z } from 'zod';

import { NOTICE } from '@/lib/notice';

export const PENDING_CONSENT_KEY = 'pending-consent';

const schema = z.object({
  version: z.literal(NOTICE.version),
  sha256: z.literal(NOTICE.sha256),
});
export type PendingConsent = z.infer<typeof schema>;

/** The user has accepted the bundled notice (and confirmed they are 18 or older). */
export async function savePendingConsent(): Promise<void> {
  const accepted: PendingConsent = { version: NOTICE.version, sha256: NOTICE.sha256 };
  await AsyncStorage.setItem(PENDING_CONSENT_KEY, JSON.stringify(accepted));
}

/**
 * The consent still to be sent, or null. One given to another notice (before the app was updated)
 * counts for nothing: the user has to accept the notice the app shows now.
 */
export async function readPendingConsent(): Promise<PendingConsent | null> {
  const stored = await AsyncStorage.getItem(PENDING_CONSENT_KEY);
  if (stored === null) return null;
  try {
    return schema.parse(JSON.parse(stored));
  } catch {
    return null;
  }
}

export async function clearPendingConsent(): Promise<void> {
  await AsyncStorage.removeItem(PENDING_CONSENT_KEY);
}
