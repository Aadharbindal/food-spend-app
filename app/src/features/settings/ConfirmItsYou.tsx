import { useState } from 'react';

import { useAuthGate } from '@/features/auth/AuthGate';
import { CodeAction, CodeStep } from '@/features/auth/CodeStep';
import { googleSignInAvailable } from '@/features/auth/google';
import { GoogleButton } from '@/features/auth/GoogleButton';
import { EMAIL_PROBLEM } from '@/features/auth/problemCopy';
import { useCodeStep } from '@/features/auth/useCodeStep';
import { useEmailStep } from '@/features/auth/useEmailStep';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';

export type ConfirmItsYouProps = {
  /** The account's address: nobody else can sign in here. */
  email: string;
  onConfirmed: () => void;
  /** The account no longer exists. */
  onGone: () => void;
};

/**
 * A fresh sign-in to the same account, by the same two ways as the first. The code step opens again
 * if Android closed the app while the user read the email.
 */
export function ConfirmItsYou({ email, onConfirmed, onGone }: ConfirmItsYouProps) {
  const { sentCode, setSentCode } = useAuthGate();
  // The code of the first sign-in is still there too, but used.
  const sent = sentCode?.again === true && sentCode.to === email ? sentCode : null;
  const [offline, setOffline] = useState(false);
  const steps = {
    onCodeSent: (to: string) => setSentCode({ to, at: Date.now(), again: true }),
    onOffline: setOffline,
    finishing: false,
    again: {
      as: email,
      onSignedIn: () => {
        setSentCode(null);
        onConfirmed();
      },
      onGone,
    },
  };
  const start = useEmailStep({ initial: email, reopenCode: () => false, ...steps });
  const code = useCodeStep({ sent, ...steps });
  const noConnection = offline && <ProblemText>{EMAIL_PROBLEM.network}</ProblemText>;

  if (sent !== null) {
    return (
      <>
        <CodeStep inSheet step={code} sent={sent} finishing={false} />
        {noConnection}
        <CodeAction step={code} finishing={false} />
      </>
    );
  }
  return (
    <>
      <SectionTitle>Confirm it’s you</SectionTitle>
      <Text tone="reading">
        Sign in again as <Text weight="semibold">{email}</Text>. Deletion starts as soon as you’re
        signed in.
      </Text>
      {noConnection}
      {start.failure && <ProblemText>{EMAIL_PROBLEM[start.failure.problem]}</ProblemText>}
      {googleSignInAvailable && (
        <GoogleButton
          label="Continue with Google"
          disabled={start.busy !== null}
          onPress={start.google}
        />
      )}
      <Button
        kind={googleSignInAvailable ? 'secondary' : 'primary'}
        label={googleSignInAvailable ? 'Email me a code instead' : 'Email me a code'}
        loading={start.busy === 'email'}
        disabled={start.busy === 'google'}
        onPress={start.sendCode}
      />
    </>
  );
}
