import { WifiOff } from 'lucide-react-native';
import { useCallback, useState } from 'react';

import { ApiError, errorCopy } from '@/lib/errors';
import { Banner } from '@/ui/primitives/Banner';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { InvoicePaper } from '@/ui/visuals/InvoicePaper';

import { useAuthGate } from './AuthGate';
import { CodeAction, CodeStep } from './CodeStep';
import { EmailAction, EmailStep } from './EmailStep';
import { EMAIL_PROBLEM } from './problemCopy';
import { useCodeStep } from './useCodeStep';
import { useEmailStep } from './useEmailStep';

const ENDED = errorCopy(new ApiError('unauthorized', 401));

/** Sign in (screen 3): Google or an email address, then the code from the email. */
export function SignInScreen() {
  const { phase, sessionEnded, sentCode, setSentCode } = useAuthGate();
  const [offline, setOffline] = useState(false);
  const finishing = phase === 'checking';

  const onCodeSent = (to: string) => setSentCode({ to, at: Date.now() });
  const steps = { onCodeSent, onOffline: setOffline };
  const emailStep = useEmailStep({ initial: sentCode?.to ?? '', ...steps });
  const codeStep = useCodeStep({ sent: sentCode, finishing, ...steps });

  const { reset } = codeStep;
  const changeEmail = useCallback(() => {
    reset();
    setSentCode(null);
    setOffline(false);
  }, [reset, setSentCode]);

  return (
    <StageScreen
      stage={<InvoicePaper scene="stack" />}
      stageHeight={tokens.size.paper.stack}
      banner={
        offline ? (
          <Banner message={EMAIL_PROBLEM.network} icon={WifiOff} />
        ) : sessionEnded ? (
          <Banner message={`${ENDED.title}. ${ENDED.body}`} />
        ) : undefined
      }
      footer={
        sentCode === null ? (
          <EmailAction step={emailStep} finishing={finishing} />
        ) : (
          <CodeAction step={codeStep} finishing={finishing} />
        )
      }
    >
      {sentCode === null ? (
        <EmailStep step={emailStep} finishing={finishing} />
      ) : (
        <CodeStep
          step={codeStep}
          sent={sentCode}
          onChangeEmail={changeEmail}
          finishing={finishing}
        />
      )}
    </StageScreen>
  );
}
