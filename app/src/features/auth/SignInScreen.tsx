import { WifiOff } from 'lucide-react-native';
import { useCallback, useRef, useState } from 'react';

import { ApiError, errorCopy } from '@/lib/errors';
import { leave } from '@/lib/leave';
import { Banner } from '@/ui/primitives/Banner';
import { StageScreen } from '@/ui/StageScreen';
import { StepHeader } from '@/ui/StepHeader';
import { tokens } from '@/ui/tokens';
import { DishOrbit } from '@/ui/visuals/DishOrbit';
import { Envelope } from '@/ui/visuals/Envelope';

import { useAuthGate } from './AuthGate';
import { CodeAction, CodeStep } from './CodeStep';
import { EmailAction, EmailStep } from './EmailStep';
import { EMAIL_PROBLEM, RESEND_AFTER_MS } from './problemCopy';
import { SignedIn } from './SignedIn';
import { useCodeStep } from './useCodeStep';
import { useEmailStep } from './useEmailStep';
import type { SentCode } from './useSentCode';

const ENDED = errorCopy(new ApiError('unauthorized', 401));

/** Sign in (screen 3): Google or an email address, then the code from the email. */
export function SignInScreen() {
  const { phase, sessionEnded, sentCode, setSentCode } = useAuthGate();
  const [offline, setOffline] = useState(false);

  const onCodeSent = (to: string) => setSentCode({ to, at: Date.now() });
  const steps = { onCodeSent, onOffline: setOffline };
  // The code step was left, maybe by accident. Its code still works, and within the minute the
  // service would refuse to send another.
  const leftCode = useRef<SentCode | null>(null);
  const reopenCode = (to: string) => {
    const code = leftCode.current;
    if (code?.to !== to || Date.now() - code.at >= RESEND_AFTER_MS) return false;
    setSentCode(code);
    return true;
  };
  const emailStep = useEmailStep({ initial: sentCode?.to ?? '', reopenCode, ...steps });
  const codeStep = useCodeStep({ sent: sentCode, ...steps });

  const { reset } = codeStep;
  const changeEmail = useCallback(() => {
    reset();
    leftCode.current = sentCode;
    setSentCode(null);
    setOffline(false);
  }, [reset, sentCode, setSentCode]);

  if (phase === 'checking') return <SignedIn as={sentCode?.to} />;
  const room = sentCode === null ? tokens.size.orbit : tokens.size.envelope;
  return (
    <StageScreen
      header={<StepHeader step={2} onBack={sentCode === null ? leave : changeEmail} />}
      stage={sentCode === null ? <DishOrbit /> : <Envelope />}
      stageLeast={room.least}
      stageTyping={room.typing}
      banner={
        offline ? (
          <Banner message={EMAIL_PROBLEM.network} icon={WifiOff} />
        ) : sessionEnded ? (
          <Banner message={`${ENDED.title}. ${ENDED.body}`} />
        ) : undefined
      }
      footer={sentCode === null ? <EmailAction step={emailStep} /> : <CodeAction step={codeStep} />}
    >
      {sentCode === null ? (
        <EmailStep step={emailStep} />
      ) : (
        <CodeStep step={codeStep} sent={sentCode} onChangeEmail={changeEmail} />
      )}
    </StageScreen>
  );
}
