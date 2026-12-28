import { useCallback, useEffect, useRef, useState } from 'react';

import { endSession, signInCalledOff } from '@/lib/session';
import { hasPassword, storedUserId, supabase } from '@/lib/supabase';

export type SessionState =
  | { status: 'loading' }
  | {
      status: 'signedOut';
      /** The session ended by itself (it expired or was revoked), not by "Sign out". */
      ended: boolean;
      /** The account itself is gone: the user deleted it. */
      deleted: boolean;
    }
  | {
      status: 'signedIn';
      userId: string;
      /** Signed in since before the app was opened, not on its sign-in screen. */
      restored: boolean;
      /** The account has a password, as far as the sign-in said. */
      hasPassword: boolean;
    };

/** Why a user's things go: they left, their account is deleted, or another user took over. */
export type UserGone = 'left' | 'deleted' | 'replaced';

/** `deleted`: because the account was deleted, which the welcome then says. */
export type SignOutOptions = { deleted?: boolean };

/**
 * Who is signed in: at first the user of the session stored on the phone, then whatever the
 * Supabase client's events say. The client reports nothing until it has tried to refresh an old
 * token, which takes about half a minute without a connection. `onUserGone` runs when a user's
 * session ends or another user takes over, before anything renders for whoever comes next.
 */
export function useSession(onUserGone: (gone: UserGone) => void): {
  session: SessionState;
  signOut: (options?: SignOutOptions) => Promise<void>;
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
    (why: { ended?: boolean; deleted?: boolean }) => {
      if (current.current.status === 'signedOut') return;
      userGone.current(why.deleted === true ? 'deleted' : 'left');
      change({ status: 'signedOut', ended: false, deleted: false, ...why });
    },
    [change],
  );

  useEffect(() => {
    let live = true;
    const signedIn = (userId: string, metadata?: { password_set?: unknown }) => {
      const before = current.current;
      if (before.status === 'signedIn' && before.userId === userId) return;
      if (before.status === 'signedIn') userGone.current('replaced');
      const restored = before.status === 'loading';
      change({ status: 'signedIn', userId, restored, hasPassword: hasPassword(metadata) });
    };
    const readStored = () =>
      void storedUserId().then(
        (userId) => {
          if (!live) return;
          if (userId === null) {
            // Nobody was signed in, so nobody is gone: a consent just given is still waiting.
            if (current.current.status === 'loading') {
              change({ status: 'signedOut', ended: false, deleted: false });
            } else {
              signedOut({ ended: true });
            }
          } else if (current.current.status === 'loading') {
            signedIn(userId);
          }
        },
        () => {
          // The storage cannot be read, so neither can a session.
          if (live && current.current.status === 'loading') {
            change({ status: 'signedOut', ended: false, deleted: false });
          }
        },
      );
    readStored();

    // No Supabase call may run inside this callback: the client holds its lock around it.
    const { data } = supabase.auth.onAuthStateChange((event, next) => {
      if (next !== null) {
        // A sign-in begun before "Sign out": its session is about to be ended (lib/session).
        if (event === 'SIGNED_IN' && signInCalledOff()) return;
        if (event !== 'SIGNED_IN' && next.user.id === left.current) return;
        left.current = null;
        signedIn(next.user.id, next.user.user_metadata);
      } else if (event === 'SIGNED_OUT') {
        // "Sign out" has changed the state already, so this session ended by itself.
        signedOut({ ended: true });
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

  const signOut = useCallback(
    async ({ deleted = false }: SignOutOptions = {}) => {
      if (current.current.status !== 'signedIn') return;
      const { userId } = current.current;
      left.current = userId;
      signedOut({ deleted });
      await endSession(userId);
    },
    [signedOut],
  );

  return { session, signOut };
}
