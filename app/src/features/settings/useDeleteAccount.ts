import { useCallback, useRef, useState } from 'react';

import { useAuthGate } from '@/features/auth/AuthGate';
import { ApiError, toApiError } from '@/lib/errors';

import { deleteAccount } from './deleteAccount';

/**
 * Where a deletion stands:
 * - `closed`: not asked for.
 * - `ask`: what goes and what stays, and the last word.
 * - `signIn`: the API wants a fresh sign-in first.
 * - `deleting`: on its way; it cannot be called off.
 * - `unsure`: no answer came, so nobody here knows whether the account is gone.
 * - `failed`: the API said no, or not all of it.
 */
export type DeletionState =
  { at: 'closed' | 'ask' | 'signIn' | 'deleting' | 'unsure' } | { at: 'failed'; error: ApiError };

/** Deleting this user's account. Once it is gone they are signed out, which clears the phone. */
export function useDeleteAccount(userId: string | undefined) {
  const { signOut } = useAuthGate();
  const [state, setState] = useState<DeletionState>({ at: 'closed' });
  const running = useRef(false);
  /** The sheet is open. Its buttons are still there for a moment while it slides away. */
  const open = useRef(false);

  const send = useCallback(
    async (freshSignIn: boolean) => {
      // A second tap can come before the button is drawn as busy.
      if (userId === undefined || running.current || !open.current) return;
      running.current = true;
      setState({ at: 'deleting' });
      try {
        const outcome = await deleteAccount(userId);
        if (outcome === 'deleted') await signOut({ deleted: true });
        // Refused straight after a sign-in: asking for another one would go round in circles.
        else if (freshSignIn) setState({ at: 'failed', error: new ApiError(outcome, 403) });
        else setState({ at: 'signIn' });
      } catch (thrown) {
        const error = toApiError(thrown);
        // Status 0: no response. With any other the API has answered: a 4xx refuses, after a 5xx a
        // part may be deleted already, and "Try again" goes on from there.
        const unanswered = error.code === 'network' && error.status === 0;
        setState(unanswered ? { at: 'unsure' } : { at: 'failed', error });
      } finally {
        running.current = false;
      }
    },
    [userId, signOut],
  );

  const ask = useCallback(() => {
    open.current = true;
    setState({ at: 'ask' });
  }, []);
  /** Not while it is on its way: its answer shows here. */
  const close = useCallback(() => {
    if (running.current) return;
    open.current = false;
    setState({ at: 'closed' });
  }, []);
  return {
    state,
    ask,
    close,
    confirm: () => void send(false),
    signedInAgain: () => void send(true),
    /** The account turned out to be gone while the user was signing in again. */
    alreadyGone: () => void signOut({ deleted: true }),
  };
}
