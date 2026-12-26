/** Where a signed-in user's consent stands, and sending the one given before sign-in. */
import { z } from 'zod';

import { apiFetch } from '@/lib/api';
import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';
import { NOTICE } from '@/lib/notice';
import { supabase } from '@/lib/supabase';
import type { components } from '@/types/api';

import { clearPendingConsent, readPendingConsent, type PendingConsent } from './pendingConsent';

/**
 * - `accepted`: this notice is accepted, or the profile could not be read (see `consentOnFile`).
 * - `never`: no consent on file: the user signed in without giving one.
 * - `outdated`: the user accepted another version of the notice.
 */
export type ConsentOutcome = 'accepted' | 'never' | 'outdated';

const consentOut: z.ZodType<components['schemas']['ConsentOut']> = z.object({
  consent_version: z.string(),
  consented_at: z.string(),
});

export type ConsentSync = {
  /** A consent waits on the phone and is sent now. */
  onSending: () => void;
  /** None waits: the one on file is looked up, which can take as long as the connection does. */
  onLookup: () => void;
  /** The user has not left since. */
  stillWanted: () => boolean;
};

/** Sends the consent waiting on the phone, if any; otherwise reads the one on file. */
export async function syncConsent(userId: string, sync: ConsentSync): Promise<ConsentOutcome> {
  const pending = await readPendingConsent();
  if (pending === null) {
    sync.onLookup();
    return consentOnFile(userId);
  }
  sync.onSending();
  await postConsent(userId, pending);
  // Cleared only now: had the app been killed before the API answered, it is sent on next start.
  // Once this user has left, what waits there is the next user's.
  if (sync.stillWanted()) await clearPendingConsent();
  return 'accepted';
}

async function postConsent(sender: string, { version, sha256 }: PendingConsent): Promise<void> {
  const body: components['schemas']['ConsentIn'] = {
    notice_version: version,
    notice_sha256: sha256,
    age_confirmed: true,
  };
  try {
    await apiFetch('/v1/consent', {
      schema: consentOut,
      sender,
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch (error) {
    // The API serves a newer notice than this app holds: only an update can show it.
    if (error instanceof ApiError && error.code === 'validation_error') appGate.requireUpdate();
    throw error;
  }
}

/**
 * The profile's notice version against the bundled one. When the profile cannot be read (no
 * connection), the app opens: it can only show what row-level security gives this user, and the
 * API refuses every write without a consent (403, which brings the consent screen).
 */
async function consentOnFile(userId: string): Promise<ConsentOutcome> {
  const { data, error } = await supabase
    .from('profiles')
    .select('consent_version')
    .eq('id', userId)
    .retry(true) // Off in the client, for the query client's reads; this one runs outside it.
    .maybeSingle();
  if (error !== null) return 'accepted';
  const version = data?.consent_version ?? null;
  if (version === null) return 'never';
  return version === NOTICE.version ? 'accepted' : 'outdated';
}
