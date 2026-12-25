import { useState } from 'react';
import { z } from 'zod';

import { signInWithGoogle } from './google';
import { sendCodeToAccount, signInWithEmailOtp, type SignInProblem } from './signIn';
import { useAttempt } from './useAttempt';

type From = 'email' | 'google';

/** The first step's state: the address, and what is going on with it or with Google. */
export function useEmailStep(options: {
  /** The address the field starts with. */
  initial: string;
  onCodeSent: (email: string) => void;
  /** Goes back to a code sent to this address a moment ago; false when there is none. */
  reopenCode: (email: string) => boolean;
  onOffline: (offline: boolean) => void;
  /** Signed in already; the app is about to open. */
  finishing: boolean;
  /**
   * For a user who has to sign in again: only as this account. `onSignedIn` runs when Google has
   * done it, `onGone` when the account no longer exists.
   */
  again?: { as: string; onSignedIn: () => void; onGone: () => void };
}) {
  const { again } = options;
  const [email, setEmail] = useState(options.initial);
  const [failure, setFailure] = useState<{ from: From; problem: SignInProblem } | null>(null);
  const { busy, run } = useAttempt<From>(options.onOffline);
  const address = z.email().safeParse(email.trim());

  const blocked = busy !== null || options.finishing;

  const start = (kind: From, step: () => Promise<unknown>, onDone?: (result: unknown) => void) => {
    if (blocked) return;
    setFailure(null);
    void run({
      kind,
      step,
      ...(onDone && { onDone }),
      onProblem: (problem) => {
        setFailure({ from: kind, problem });
        if (problem === 'account_gone') again?.onGone();
      },
    });
  };
  return {
    email,
    busy,
    failure,
    /** What was typed is a whole address. */
    valid: address.success,
    change: (typed: string) => {
      // Not `editable={false}`: that closes the keyboard, which the code step needs next.
      if (blocked) return;
      setEmail(typed);
      setFailure(null);
    },
    sendCode: () => {
      if (!address.success) return;
      const to = address.data;
      if (!blocked && options.reopenCode(to)) return;
      start(
        'email',
        () => (again ? sendCodeToAccount(to) : signInWithEmailOtp(to)),
        () => options.onCodeSent(to),
      );
    },
    google: () =>
      start(
        'google',
        () => signInWithGoogle(again?.as),
        // Not when the sheet was only closed.
        (result) => result === 'signed_in' && again?.onSignedIn(),
      ),
  };
}
export type EmailStepState = ReturnType<typeof useEmailStep>;
