import { useCallback, useEffect, useRef, useState } from 'react';

import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';

import { syncConsent, type ConsentOutcome, type ConsentSync } from './syncConsent';

/** How long a new sign-in waits for the profile before the app opens without it. */
const PROFILE_LIMIT_MS = 1_500;

export type ConsentStatus = {
  /**
   * `checking` until it is known whether a consent waits on the phone, then `sending` while that
   * one is on its way or `lookup` while the one on file is read; `failed` when a consent could not
   * be sent.
   */
  outcome: ConsentOutcome | 'checking' | 'sending' | 'lookup' | 'failed';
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
 * agree, or to try again). One sync runs at a time, so a consent is never posted twice at once; one
 * that only looks the consent up makes way for the next.
 *
 * A lookup that takes long counts as `accepted` for the time being, and its answer still comes.
 */
export function useConsentStatus(userId: string | null): {
  status: ConsentStatus;
  sync: () => Promise<void>;
} {
  const [held, setHeld] = useState(NOBODY);
  // Whoever signs in next is checked afresh, also when it is the same user.
  if (userId === null && held !== NOBODY) setHeld(NOBODY);
  /** The sync under way; a new object each time, so an answer that comes too late is known. */
  const running = useRef<{ lookingUp: boolean } | null>(null);

  const sync = useCallback(async () => {
    if (userId === null || running.current?.lookingUp === false) return;
    const run = { lookingUp: false };
    running.current = run;
    const stillWanted = () => running.current === run;
    let sent = false;
    let limit: ReturnType<typeof setTimeout> | undefined;
    const move = (from: ConsentStatus['outcome'], outcome: ConsentStatus['outcome']) => {
      if (!stillWanted()) return;
      setHeld((current) =>
        current.userId === userId && current.status.outcome === from
          ? { ...current, status: { ...current.status, outcome, busy: outcome === 'sending' } }
          : current,
      );
    };
    setHeld((current) => {
      const status = current.userId === userId ? { ...current.status, busy: true } : CHECKING;
      return { userId, status, recorded: false };
    });
    const status = await outcomeFor(userId, {
      stillWanted,
      onSending: () => {
        sent = true;
        move('checking', 'sending');
      },
      onLookup: () => {
        run.lookingUp = true;
        move('checking', 'lookup');
        limit = setTimeout(() => move('lookup', 'accepted'), PROFILE_LIMIT_MS);
      },
    });
    clearTimeout(limit);
    // The user left meanwhile, or a newer sync took over: this answer is an old one.
    if (!stillWanted()) return;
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

async function outcomeFor(userId: string, sync: ConsentSync): Promise<ConsentStatus> {
  try {
    return { outcome: await syncConsent(userId, sync), error: null, busy: false };
  } catch (error) {
    const failure = error instanceof ApiError ? error : new ApiError('unexpected', 0);
    return { outcome: 'failed', error: failure, busy: false };
  }
}
