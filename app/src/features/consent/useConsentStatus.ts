import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError } from '@/lib/errors';

import { syncConsent, type ConsentOutcome } from './syncConsent';

export type ConsentStatus = {
  /** `checking` until the first answer; `failed` when a consent could not be sent. */
  outcome: ConsentOutcome | 'checking' | 'failed';
  /** Why it failed. */
  error: ApiError | null;
  /** A check or a post is running. */
  busy: boolean;
};

const CHECKING: ConsentStatus = { outcome: 'checking', error: null, busy: true };

/**
 * The consent of the signed-in user: checked when they sign in, and again on `sync()` (after they
 * agree, or to try again). One sync runs at a time, so a consent is never posted twice at once.
 */
export function useConsentStatus(userId: string | null): {
  status: ConsentStatus;
  sync: () => Promise<void>;
} {
  const [held, setHeld] = useState<{ userId: string | null; status: ConsentStatus }>({
    userId: null,
    status: CHECKING,
  });
  const running = useRef<string | null>(null);

  const sync = useCallback(async () => {
    if (userId === null || running.current === userId) return;
    running.current = userId;
    setHeld((current) =>
      current.userId === userId
        ? { userId, status: { ...current.status, busy: true } }
        : { userId, status: CHECKING },
    );
    const status = await outcomeFor(userId);
    // Someone else signed in meanwhile: this answer is not about them.
    if (running.current !== userId) return;
    running.current = null;
    setHeld({ userId, status });
  }, [userId]);

  useEffect(() => {
    void sync();
  }, [sync]);

  return { status: held.userId === userId ? held.status : CHECKING, sync };
}

async function outcomeFor(userId: string): Promise<ConsentStatus> {
  try {
    return { outcome: await syncConsent(userId), error: null, busy: false };
  } catch (error) {
    const failure = error instanceof ApiError ? error : new ApiError('unexpected', 0);
    return { outcome: 'failed', error: failure, busy: false };
  }
}
