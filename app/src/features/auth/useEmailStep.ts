import { useState } from 'react';
import { Keyboard } from 'react-native';
import { z } from 'zod';

import { signInWithGoogle } from './google';
import { logInWithPassword, sendCode, type CodeUse, type SignInProblem } from './signIn';
import { typedEmail } from './typedEmail';
import { useAttempt } from './useAttempt';

type From = 'email' | 'google' | 'password';

/** The first step's state: the address, and what is going on with it, a password or Google. */
export function useEmailStep(options: {
  use: CodeUse;
  /** The address the field starts with. */
  initial: string;
  onCodeSent: (email: string) => void;
  /** Goes back to a code sent to this address a moment ago; false when there is none. */
  reopenCode: (email: string) => boolean;
  onOffline: (offline: boolean) => void;
  /**
   * For a user who has to sign in again: only as this account. `onSignedIn` runs when Google has
   * done it, `onGone` when the account no longer exists.
   */
  again?: { as: string; onSignedIn: () => void; onGone: () => void };
}) {
  const { again, use } = options;
  const [email, setEmail] = useState(options.initial);
  const [failure, setFailure] = useState<{ from: From; problem: SignInProblem } | null>(null);
  /** The way tried last: once the user is signed in, the way they came. */
  const [last, setLast] = useState<From | null>(null);
  const { busy, run } = useAttempt<From>(options.onOffline);
  const address = z.email().safeParse(email.trim());

  const blocked = busy !== null;

  const start = (kind: From, step: () => Promise<unknown>, onDone?: (result: unknown) => void) => {
    if (blocked) return;
    setFailure(null);
    setLast(kind);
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
    /** Whose password was used; Google does not tell. */
    loggedInAs: last === 'password' ? email.trim() : undefined,
    /** What was typed is a whole address. */
    valid: address.success,
    change: (typed: string) => {
      // Not `editable={false}`: that closes the keyboard, which the code step needs next.
      if (blocked) return;
      setEmail(typed);
      typedEmail.keep(typed);
      setFailure(null);
    },
    /** What the last attempt said no longer describes what is typed. */
    clearFailure: () => setFailure(null),
    logIn: (password: string) => {
      if (!address.success) return setFailure({ from: 'email', problem: 'bad_email' });
      const { data: as } = address;
      // Android leaves the keyboard open over the screen that comes next.
      start('password', () => logInWithPassword(as, password), Keyboard.dismiss);
    },
    sendCode: () => {
      if (!address.success) return setFailure({ from: 'email', problem: 'bad_email' });
      const to = address.data;
      if (!blocked && options.reopenCode(to)) return;
      start(
        'email',
        () => sendCode(to, use),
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
