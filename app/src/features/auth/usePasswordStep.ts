import { useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Keyboard } from 'react-native';

import { ACCOUNT_QUERY_KEY } from '@/features/settings/queries';

import { passwordRules } from './password';
import { EMAIL_PROBLEM } from './problemCopy';
import { choosePassword, SignInError } from './signIn';
import { useAttempt } from './useAttempt';

/** Choosing a password: what was typed, whether it will do, and what became of it. */
export function usePasswordStep(options: {
  /** Of the account: a password must not be its address. */
  email: string;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const { busy, run } = useAttempt<'save'>(setOffline);
  const rules = passwordRules(password, options.email);
  /** A password sent without an answer coming back: the service may have it already. */
  const unanswered = useRef<string | null>(null);

  const choose = async () => {
    try {
      await choosePassword(password);
    } catch (error) {
      const failed = SignInError.from(error);
      const kept = failed.problem === 'same_password' && unanswered.current === password;
      if (failed.problem === 'network') unanswered.current = password;
      if (!kept) throw failed;
    }
    await queryClient.invalidateQueries({ queryKey: ACCOUNT_QUERY_KEY });
  };
  const ready = rules.long && rules.hardToGuess;
  return {
    password,
    rules,
    problem: offline ? EMAIL_PROBLEM.network : problem,
    busy: busy !== null,
    ready,
    change: (typed: string) => {
      if (busy !== null) return;
      setPassword(typed);
      setProblem(null);
      setOffline(false);
    },
    save: () => {
      if (!ready) return;
      setProblem(null);
      void run({
        kind: 'save',
        step: choose,
        onDone: () => {
          Keyboard.dismiss();
          options.onDone();
        },
        onProblem: (failed) => setProblem(EMAIL_PROBLEM[failed]),
      });
    },
  };
}
export type PasswordStepState = ReturnType<typeof usePasswordStep>;
