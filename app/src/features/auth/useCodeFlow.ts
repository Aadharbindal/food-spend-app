import { useCallback, useRef, useState } from 'react';

import { useAuthGate } from './AuthGate';
import { RESEND_AFTER_MS } from './problemCopy';
import type { CodeUse } from './signIn';
import { typedEmail } from './typedEmail';
import { useCodeStep } from './useCodeStep';
import { useEmailStep } from './useEmailStep';
import type { SentCode } from './useSentCode';

/** An address, then the code sent to it: what signing up, logging in and a reset share. */
export function useCodeFlow(use: CodeUse) {
  const { sentCode, setSentCode } = useAuthGate();
  // A code of another screen is none of this one's business.
  const sent = sentCode?.for === use ? sentCode : null;
  const [offline, setOffline] = useState(false);

  const onCodeSent = (to: string) => setSentCode({ to, at: Date.now(), for: use });
  // The code step was left, maybe by accident. Its code still works, and within the minute the
  // service would refuse to send another.
  const leftCode = useRef<SentCode | null>(null);
  const reopenCode = (to: string) => {
    const code = leftCode.current;
    if (code?.to !== to || Date.now() - code.at >= RESEND_AFTER_MS) return false;
    setSentCode(code);
    return true;
  };
  const steps = { use, onCodeSent, onOffline: setOffline };
  const email = useEmailStep({ initial: sent?.to ?? typedEmail.read(), reopenCode, ...steps });
  const code = useCodeStep({ sent, ...steps });

  const { reset } = code;
  const changeEmail = useCallback(() => {
    reset();
    leftCode.current = sent;
    setSentCode(null);
    setOffline(false);
  }, [reset, sent, setSentCode]);

  return { use, sent, offline, setOffline, email, code, changeEmail };
}
export type CodeFlow = ReturnType<typeof useCodeFlow>;
