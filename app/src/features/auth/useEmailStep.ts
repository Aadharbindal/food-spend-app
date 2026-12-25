import { useState } from 'react';
import { z } from 'zod';

import { signInWithGoogle } from './google';
import { signInWithEmailOtp, type SignInProblem } from './signIn';
import { useAttempt } from './useAttempt';

type From = 'email' | 'google';

/** The first step's state: the address, and what is going on with it or with Google. */
export function useEmailStep(options: {
  /** The address the field starts with. */
  initial: string;
  onCodeSent: (email: string) => void;
  onOffline: (offline: boolean) => void;
}) {
  const [email, setEmail] = useState(options.initial);
  const [failure, setFailure] = useState<{ from: From; problem: SignInProblem } | null>(null);
  const { busy, run } = useAttempt<From>(options.onOffline);
  const address = z.email().safeParse(email.trim());

  const start = (kind: From, step: () => Promise<unknown>, onDone?: () => void) => {
    if (busy !== null) return;
    setFailure(null);
    void run({
      kind,
      step,
      ...(onDone && { onDone }),
      onProblem: (problem) => setFailure({ from: kind, problem }),
    });
  };
  return {
    email,
    busy,
    failure,
    /** What was typed is a whole address. */
    valid: address.success,
    change: (typed: string) => {
      setEmail(typed);
      setFailure(null);
    },
    sendCode: () => {
      if (!address.success) return;
      const to = address.data;
      start(
        'email',
        () => signInWithEmailOtp(to),
        () => options.onCodeSent(to),
      );
    },
    google: () => start('google', signInWithGoogle),
  };
}
export type EmailStepState = ReturnType<typeof useEmailStep>;
