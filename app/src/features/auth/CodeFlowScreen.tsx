import { WifiOff } from 'lucide-react-native';
import { useEffect, type ReactNode } from 'react';

import { ApiError, errorCopy } from '@/lib/errors';
import { BackHeader } from '@/ui/BackHeader';
import { Banner } from '@/ui/primitives/Banner';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { useHardwareBack } from '@/ui/useHardwareBack';
import { DishOrbit } from '@/ui/visuals/DishOrbit';
import { Envelope } from '@/ui/visuals/Envelope';
import { preloadSuccessTile } from '@/ui/visuals/SuccessTile';

import { useAuthGate } from './AuthGate';
import { CodeAction, CodeStep } from './CodeStep';
import { FinishScreen } from './FinishScreen';
import { EMAIL_PROBLEM } from './problemCopy';
import { SignedIn } from './SignedIn';
import type { CodeFlow } from './useCodeFlow';

const ENDED = errorCopy(new ApiError('unauthorized', 401));

export type CodeFlowScreenProps = {
  flow: CodeFlow;
  /** Back from the first step. */
  onBack: () => void;
  /** The first step's action, for the footer. */
  action: ReactNode;
  /** Who signed in without a code, where that is known. */
  as?: string | undefined;
  /** The first step. */
  children: ReactNode;
};

/**
 * Signing up, logging in and a forgotten password: each has a first step of its own, and the same
 * code step, password step and "You're in" after it.
 */
export function CodeFlowScreen({ flow, onBack, action, as, children }: CodeFlowScreenProps) {
  const { phase, sessionEnded, greeted } = useAuthGate();
  const { sent, offline, code, changeEmail } = flow;
  // "You're in" comes next and should not have to wait for its picture.
  useEffect(preloadSuccessTile, []);
  // The code step has its own way back.
  useHardwareBack(sent === null && phase === 'signedOut' ? onBack : undefined);

  if (phase === 'finishing' && sent !== null && (flow.use === 'signup' || flow.use === 'reset')) {
    return <FinishScreen use={flow.use} email={sent.to} />;
  }
  if (phase === 'checking') return <SignedIn as={sent?.to ?? as} onSeen={greeted} />;
  const room = sent === null ? tokens.size.orbit : tokens.size.envelope;
  return (
    <StageScreen
      header={<BackHeader onBack={sent === null ? onBack : changeEmail} />}
      stage={sent === null ? <DishOrbit /> : <Envelope />}
      stageLeast={room.least}
      stageTyping={room.typing}
      banner={
        offline ? (
          <Banner message={EMAIL_PROBLEM.network} icon={WifiOff} />
        ) : sessionEnded && sent === null && flow.use !== 'signup' ? (
          <Banner message={`${ENDED.title}. ${ENDED.body}`} />
        ) : undefined
      }
      footer={sent === null ? action : <CodeAction step={code} />}
    >
      {sent === null ? children : <CodeStep step={code} sent={sent} onChangeEmail={changeEmail} />}
    </StageScreen>
  );
}
