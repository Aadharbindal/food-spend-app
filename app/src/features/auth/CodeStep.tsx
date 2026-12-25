import { useEffect } from 'react';
import { BackHandler, StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { CODE_LENGTH, CodeInput } from './CodeInput';
import type { CodeStepState } from './useCodeStep';
import { useCountdown } from './useCountdown';
import type { SentCode } from './useSentCode';

/** Supabase sends one address at most one code a minute. */
const RESEND_AFTER_MS = 60_000;

type StepProps = {
  step: CodeStepState;
  /** Signed in already; the app is about to open. */
  finishing: boolean;
};
export type CodeStepProps = StepProps & { sent: SentCode; onChangeEmail: () => void };

/** The 6-digit code from the email. */
export function CodeStep({ step, sent, onChangeEmail, finishing }: CodeStepProps) {
  const wait = useCountdown(sent.at + RESEND_AFTER_MS);
  const blocked = step.busy !== null || finishing;

  // Back means "another address", not "leave the sign-in".
  useEffect(() => {
    const back = BackHandler.addEventListener('hardwareBackPress', () => {
      onChangeEmail();
      return true;
    });
    return () => back.remove();
  }, [onChangeEmail]);

  return (
    <>
      <Text variant="h1" weight="bold" accessibilityRole="header">
        Check your email
      </Text>
      <Text tone="muted" style={styles.lead}>
        We sent a code to <Text weight="semibold">{sent.to}</Text>
      </Text>
      <CodeInput value={step.code} onChange={step.change} rejected={step.rejected} />
      {step.problem !== null && <ProblemText>{step.problem}</ProblemText>}
      <View style={styles.links}>
        {wait > 0 ? (
          <Text tone="muted" tabular style={styles.wait}>
            {`New code in ${Math.floor(wait / 60)}:${String(wait % 60).padStart(2, '0')}`}
          </Text>
        ) : (
          <TextLink label="Send a new code" disabled={blocked} onPress={step.resend} />
        )}
        <TextLink label="Change email" disabled={blocked} onPress={onChangeEmail} />
      </View>
    </>
  );
}

/** The step's action, for the screen's footer. The code checks itself: this is to try again. */
export function CodeAction({ step, finishing }: StepProps) {
  return (
    <Button
      kind="primary"
      label="Verify"
      disabled={step.code.length < CODE_LENGTH || step.busy === 'resend'}
      loading={step.busy === 'verify' || finishing}
      onPress={step.verify}
    />
  );
}

const styles = StyleSheet.create({
  lead: { marginTop: tokens.space.xxs },
  links: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    columnGap: tokens.space.md,
    rowGap: tokens.space.xs,
    marginTop: tokens.space.xs,
  },
  wait: { minHeight: tokens.size.touchTarget, textAlignVertical: 'center' },
});
