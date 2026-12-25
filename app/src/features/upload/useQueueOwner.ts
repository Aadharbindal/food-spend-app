import { useEffect, useRef } from 'react';

import type { SessionState } from '@/features/auth/useSession';
import { mayBeDeleted, notDeleted } from '@/features/settings/deletionSent';
import { forgetUnsaved, keepUnsavedOf } from '@/lib/shareIntake';
import { claimQueue, releaseQueue, suspendQueue } from '@/lib/uploadQueue';

/**
 * Ties the upload queue to the signed-in user: nobody else's files are ever sent or kept. After
 * "Sign out" they are deleted; when a session ended by itself they wait for the same user, unless
 * that user was deleting their account: nobody would come back for them.
 */
export function useQueueOwner(session: SessionState): void {
  const user = useRef<string | null>(null);
  useEffect(() => {
    if (session.status === 'signedIn') {
      user.current = session.userId;
      claimQueue(session.userId);
      keepUnsavedOf(session.userId);
      // Nobody can sign in to a deleted account, so whatever was sent before did not delete it.
      notDeleted();
    } else if (session.status === 'signedOut' && user.current !== null) {
      const waits = session.ended && !mayBeDeleted(user.current);
      user.current = null;
      if (waits) suspendQueue();
      else {
        releaseQueue();
        forgetUnsaved();
      }
    }
  }, [session]);
}
