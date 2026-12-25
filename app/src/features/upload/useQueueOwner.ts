import { useEffect, useRef } from 'react';

import type { SessionState } from '@/features/auth/useSession';
import { forgetUnsaved } from '@/lib/shareIntake';
import { claimQueue, releaseQueue, suspendQueue } from '@/lib/uploadQueue';

/**
 * Ties the upload queue to the signed-in user: nobody else's files are ever sent or kept. After
 * "Sign out" they are deleted; when a session ended by itself they wait for the same user.
 */
export function useQueueOwner(session: SessionState): void {
  const signedIn = useRef(false);
  useEffect(() => {
    if (session.status === 'signedIn') {
      signedIn.current = true;
      claimQueue(session.userId);
    } else if (session.status === 'signedOut' && signedIn.current) {
      signedIn.current = false;
      if (session.ended) suspendQueue();
      else {
        releaseQueue();
        forgetUnsaved();
      }
    }
  }, [session]);
}
