import { useCallback, useState } from 'react';
import { Keyboard } from 'react-native';

import { CODE_LENGTH } from './CodeInput';
import { codeProblemCopy } from './problemCopy';
import { sendCodeToAccount, signInWithEmailOtp, verifyOtp, type SignInProblem } from './signIn';
import { useAttempt } from './useAttempt';
import type { SentCode } from './useSentCode';

/** The second step's state: the digits typed so far, and what became of them. */
export function useCodeStep(options: {
  /** Null while no code is under way: then nothing here is used. */
  sent: SentCode | null;
  onCodeSent: (email: string) => void;
  onOffline: (offline: boolean) => void;
  /** Signed in already; the app is about to open. */
  finishing: boolean;
  /**
   * For a user who has to sign in again; `onSignedIn` runs when the code was right, `onGone` when
   * their account no longer exists.
   */
  again?: { onSignedIn: () => void; onGone: () => void };
}) {
  const { sent, onCodeSent, onOffline, finishing, again } = options;
  const [code, setCode] = useState('');
  const [rejected, setRejected] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { busy, run, abandon } = useAttempt<'verify' | 'resend'>(onOffline);

  /** Back to an empty step, whatever is still on its way. */
  const reset = useCallback(() => {
    abandon();
    setCode('');
    setRejected(null);
    setProblem(null);
  }, [abandon]);

  const fail = (failed: SignInProblem, sentAt: number) =>
    setProblem(codeProblemCopy(failed, Date.now() - sentAt));

  const verify = (entered: string) => {
    if (sent === null || busy !== null) return;
    setProblem(null);
    void run({
      kind: 'verify',
      step: () => verifyOtp(sent.to, entered),
      // Android leaves it open over the screen that comes next.
      onDone: () => {
        Keyboard.dismiss();
        again?.onSignedIn();
      },
      onProblem: (failed) => {
        fail(failed, sent.at);
        if (failed === 'bad_code') {
          setRejected(entered);
          setCode('');
        }
      },
    });
  };
  return {
    code,
    rejected,
    problem,
    busy,
    reset,
    verify: () => verify(code),
    /** The code is checked as soon as it is complete. */
    change: (entered: string) => {
      // Not `editable={false}`: that closes the keyboard, which a wrong code needs again at once.
      if (busy !== null || finishing) return;
      setCode(entered);
      // An emptied field reports a change too: only a new digit takes the refused code away.
      if (entered !== '') {
        setRejected(null);
        setProblem(null);
      }
      if (entered.length === CODE_LENGTH && entered !== code) verify(entered);
    },
    resend: () => {
      if (sent === null || busy !== null) return;
      setProblem(null);
      void run({
        kind: 'resend',
        step: () => (again ? sendCodeToAccount(sent.to) : signInWithEmailOtp(sent.to)),
        onDone: () => {
          setCode('');
          setRejected(null);
          onCodeSent(sent.to);
        },
        onProblem: (failed) => {
          fail(failed, sent.at);
          if (failed === 'account_gone') again?.onGone();
        },
      });
    },
  };
}
export type CodeStepState = ReturnType<typeof useCodeStep>;
