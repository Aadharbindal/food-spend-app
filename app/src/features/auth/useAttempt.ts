import { useCallback, useEffect, useRef, useState } from 'react';

import { SignInError, type SignInProblem } from './signIn';

export type Attempt<Kind extends string> = {
  kind: Kind;
  step: () => Promise<unknown>;
  /** Gets what the step gave. */
  onDone?: (result: unknown) => void;
  onProblem: (problem: SignInProblem) => void;
};

/**
 * Runs one sign-in request at a time and says how it went. A lost connection goes to `onOffline`
 * (the screen's banner), any other problem to the attempt. An abandoned one says nothing more.
 */
export function useAttempt<Kind extends string>(onOffline: (offline: boolean) => void) {
  const [busy, setBusy] = useState<Kind | null>(null);
  const current = useRef<Attempt<Kind> | null>(null);

  const abandon = useCallback(() => {
    current.current = null;
    setBusy(null);
  }, []);
  useEffect(() => abandon, [abandon]);

  const run = async (attempt: Attempt<Kind>) => {
    if (current.current !== null) return;
    current.current = attempt;
    const abandoned = () => current.current !== attempt;
    setBusy(attempt.kind);
    onOffline(false);
    try {
      const result = await attempt.step();
      if (!abandoned()) attempt.onDone?.(result);
    } catch (error) {
      if (abandoned()) return;
      const { problem } = SignInError.from(error);
      if (problem === 'network') onOffline(true);
      else attempt.onProblem(problem);
    } finally {
      if (!abandoned()) abandon();
    }
  };
  return { busy, run, abandon };
}
