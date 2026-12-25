import { useCallback, useEffect, useRef, useState } from 'react';

import { forgetStoredSession, storedUserId, supabase } from '@/lib/supabase';
import { within } from '@/lib/timeout';

/** How long the client may take to sign out before the session is taken off the phone for it. */
const SIGN_OUT_LIMIT_MS = 2_000;

export type SessionState =
  | { status: 'loading' }
  | {
      status: 'signedOut';
      /** The session ended by itself (it expired or was revoked), not by "Sign out". */
      ended: boolean;
    }
  | {
      status: 'signedIn';
      userId: string;
      /** Signed in since before the app was opened, not on its sign-in screen. */
      restored: boolean;
    };

/**
 * Who is signed in: at first the user of the session stored on the phone, then whatever the
 * Supabase client's events say. The client reports nothing until it has tried to refresh an old
 * token, which takes about half a minute without a connection. `onUserGone` runs when a user's
 * session ends or another user takes over, before anything renders for whoever comes next.
 */
export function useSession(onUserGone: (next: 'nobody' | 'another user') => void): {
  session: SessionState;
  signOut: () => Promise<void>;
} {
  const [session, setSession] = useState<SessionState>({ status: 'loading' });
  const current = useRef<SessionState>(session);
  /** Who pressed "Sign out" last: a refresh still on its way must not bring them back. */
  const left = useRef<string | null>(null);
  const userGone = useRef(onUserGone);
  useEffect(() => {
    userGone.current = onUserGone;
  }, [onUserGone]);

  const change = useCallback((next: SessionState) => {
    current.current = next;
    setSession(next);
  }, []);
  const signedOut = useCallback(
    (ended: boolean) => {
      if (current.current.status === 'signedOut') return;
      userGone.current('nobody');
      change({ status: 'signedOut', ended });
    },
    [change],
  );

  useEffect(() => {
    let live = true;
    const signedIn = (userId: string) => {
      const before = current.current;
      if (before.status === 'signedIn' && before.userId === userId) return;
      if (before.status === 'signedIn') userGone.current('another user');
      change({ status: 'signedIn', userId, restored: before.status === 'loading' });
    };
    const readStored = () =>
      void storedUserId().then(
        (userId) => {
          if (!live) return;
          if (userId === null) {
            // Nobody was signed in, so nobody is gone: a consent just given is still waiting.
            if (current.current.status === 'loading') change({ status: 'signedOut', ended: false });
            else signedOut(true);
          } else if (current.current.status === 'loading') {
            signedIn(userId);
          }
        },
        () => {
          // The storage cannot be read, so neither can a session.
          if (live && current.current.status === 'loading') {
            change({ status: 'signedOut', ended: false });
          }
        },
      );
    readStored();

    // No Supabase call may run inside this callback: the client holds its lock around it.
    const { data } = supabase.auth.onAuthStateChange((event, next) => {
      if (next !== null) {
        if (event !== 'SIGNED_IN' && next.user.id === left.current) return;
        left.current = null;
        signedIn(next.user.id);
      } else if (event === 'SIGNED_OUT') {
        // "Sign out" has changed the state already, so this session ended by itself.
        signedOut(true);
      } else if (event === 'INITIAL_SESSION') {
        // Null also when an old token could not be refreshed for want of a connection.
        readStored();
      }
    });
    return () => {
      live = false;
      data.subscription.unsubscribe();
    };
  }, [change, signedOut]);

  const signOut = useCallback(async () => {
    if (current.current.status !== 'signedIn') return;
    const { userId } = current.current;
    left.current = userId;
    signedOut(false);
    // `local`: this phone only. The client also revokes the session at the service.
    const revoked = supabase.auth.signOut({ scope: 'local' }).catch(() => undefined);
    // It first waits for a refresh under way, up to half a minute without a connection. The app
    // may be closed before that, and the session must not be there on the next start.
    await within(revoked, SIGN_OUT_LIMIT_MS, undefined);
    try {
      if ((await storedUserId()) === userId) await forgetStoredSession();
    } catch {
      // The client is still removing it.
    }
  }, [signedOut]);

  return { session, signOut };
}
