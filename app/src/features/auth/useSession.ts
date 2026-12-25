import { useEffect, useRef, useState } from 'react';

import { storedUserId, supabase } from '@/lib/supabase';

export type SessionState =
  | { status: 'loading' }
  | {
      status: 'signedOut';
      /** The session ended by itself (it expired or was revoked), not by "Sign out". */
      ended: boolean;
    }
  | { status: 'signedIn'; userId: string };

/**
 * Who is signed in, following the Supabase client's events. `onUserGone` runs when a user's
 * session ends or another user takes over, before anything renders for whoever comes next.
 */
export function useSession(onUserGone: (next: 'nobody' | 'another user') => void): {
  session: SessionState;
  signOut: () => Promise<void>;
} {
  const [session, setSession] = useState<SessionState>({ status: 'loading' });
  const current = useRef<SessionState>(session);
  const leaving = useRef(false);
  const userGone = useRef(onUserGone);
  useEffect(() => {
    userGone.current = onUserGone;
  }, [onUserGone]);

  useEffect(() => {
    let live = true;
    const change = (next: SessionState) => {
      current.current = next;
      setSession(next);
    };
    const signedIn = (userId: string) => {
      const before = current.current;
      if (before.status === 'signedIn' && before.userId === userId) return;
      if (before.status === 'signedIn') userGone.current('another user');
      change({ status: 'signedIn', userId });
    };
    const signedOut = () => {
      if (current.current.status === 'signedOut') return;
      const ended = current.current.status === 'signedIn' && !leaving.current;
      leaving.current = false;
      userGone.current('nobody');
      change({ status: 'signedOut', ended });
    };

    // No Supabase call may run inside this callback: the client holds its lock around it.
    const { data } = supabase.auth.onAuthStateChange((event, next) => {
      if (next !== null) {
        signedIn(next.user.id);
      } else if (event === 'SIGNED_OUT') {
        signedOut();
      } else if (event === 'INITIAL_SESSION') {
        // Null also when an old token could not be refreshed for want of a connection.
        void storedUserId()
          .catch(() => null)
          .then((userId) => {
            if (!live || current.current.status !== 'loading') return;
            // Nobody was signed in, so nobody is gone: a consent just given is still waiting.
            if (userId === null) change({ status: 'signedOut', ended: false });
            else signedIn(userId);
          });
      }
    });
    return () => {
      live = false;
      data.subscription.unsubscribe();
    };
  }, []);

  const signOut = async () => {
    leaving.current = true;
    // `local`: this phone only. The client forgets the session first, so it works offline too.
    await supabase.auth.signOut({ scope: 'local' });
  };

  return { session, signOut };
}
