import { useCallback, useEffect, useRef, useState } from 'react';

import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';

import { syncConsent, type ConsentOutcome } from './syncConsent';

export type ConsentStatus = {
  /**
   * `checking` until the first answer, `sending` when that is the answer to a consent on its way;
   * `failed` when a consent could not be sent.
   */
  outcome: ConsentOutcome | 'checking' | 'sending' | 'failed';
  /** Why it failed. */
  error: ApiError | null;
  /** A check or a post is running. */
  busy: boolean;
};

const CHECKING: ConsentStatus = { outcome: 'checking', error: null, busy: true };

type Held = {
  userId: string | null;
  status: ConsentStatus;
  /** This status is the API's yes to a consent that was just sent. */
  recorded: boolean;
};
const NOBODY: Held = { userId: null, status: CHECKING, recorded: false };

/**
 * The consent of the signed-in user: checked when they sign in, and again on `sync()` (after they
 * agree, or to try again). One sync runs at a time, so a consent is never posted twice at once.
 */
export function useConsentStatus(userId: string | null): {
  status: ConsentStatus;
  sync: () => Promise<void>;
} {
  const [held, setHeld] = useState(NOBODY);
  // Whoever signs in next is checked afresh, also when it is the same user.
  if (userId === null && held !== NOBODY) setHeld(NOBODY);
  /** The sync under way; a new object each time, so an answer that comes too late is known. */
  const running = useRef<object | null>(null);

  const sync = useCallback(async () => {
    if (userId === null || running.current !== null) return;
    const run = {};
    running.current = run;
    let sent = false;
    setHeld((current) => {
      const status = current.userId === userId ? { ...current.status, busy: true } : CHECKING;
      return { userId, status, recorded: false };
    });
    const status = await outcomeFor(userId, () => {
      sent = true;
      setHeld((current) =>
        current.userId === userId && current.status.outcome === 'checking'
          ? { ...current, status: { ...current.status, outcome: 'sending' } }
          : current,
      );
    });
    // The user left meanwhile: this answer is not about whoever is here now.
    if (running.current !== run) return;
    running.current = null;
    setHeld({ userId, status, recorded: sent && status.outcome === 'accepted' });
  }, [userId]);

  useEffect(() => {
    void sync();
    return () => {
      running.current = null;
    };
  }, [sync]);

  // Only once the accepted status is on the screen: lifting the block before it would close the
  // app's own screens for a moment, and they would come back empty.
  useEffect(() => {
    if (held.recorded) appGate.consentGiven();
  }, [held]);

  return { status: held.userId === userId ? held.status : CHECKING, sync };
}

async function outcomeFor(userId: string, onSending: () => void): Promise<ConsentStatus> {
  try {
    return { outcome: await syncConsent(userId, onSending), error: null, busy: false };
  } catch (error) {
    const failure = error instanceof ApiError ? error : new ApiError('unexpected', 0);
    return { outcome: 'failed', error: failure, busy: false };
  }
}
