import { useEffect, useState } from 'react';
import { BackHandler, StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { CODE_LENGTH, CodeInput } from './CodeInput';
import { openEmailApp } from './openEmailApp';
import { RESEND_AFTER_MS } from './problemCopy';
import type { CodeStepState } from './useCodeStep';
import { useCountdown } from './useCountdown';
import type { SentCode } from './useSentCode';

type StepProps = { step: CodeStepState };
export type CodeStepProps = StepProps & {
  sent: SentCode;
  /** Not for a user who has to sign in again: their address is fixed. */
  onChangeEmail?: () => void;
  /** Part of a sheet, whose screen has its own main heading. */
  inSheet?: boolean;
};

const TITLE = 'Check your email';

/** The 6-digit code from the email. */
export function CodeStep({ step, sent, onChangeEmail, inSheet = false }: CodeStepProps) {
  const blocked = step.busy !== null;

  // Back means "another address", not "leave the sign-in".
  useEffect(() => {
    if (onChangeEmail === undefined) return;
    const back = BackHandler.addEventListener('hardwareBackPress', () => {
      onChangeEmail();
      return true;
    });
    return () => back.remove();
  }, [onChangeEmail]);

  return (
    <>
      {inSheet ? (
        <SectionTitle>{TITLE}</SectionTitle>
      ) : (
        <Text variant="h1" weight="bold" accessibilityRole="header" style={styles.centred}>
          {TITLE}
        </Text>
      )}
      <Text tone="muted" style={[styles.lead, !inSheet && styles.centred]}>
        We sent a code to <Text weight="semibold">{sent.to}</Text>
      </Text>
      <CodeInput value={step.code} onChange={step.change} rejected={step.rejected} />
      {step.problem !== null && <ProblemText>{step.problem}</ProblemText>}
      <View style={styles.links}>
        <Resend key={sent.at} sentAt={sent.at} disabled={blocked} onPress={step.resend} />
        {onChangeEmail && (
          <TextLink label="Change email" disabled={blocked} onPress={onChangeEmail} />
        )}
      </View>
    </>
  );
}

type ResendProps = { sentAt: number; disabled: boolean; onPress: () => void };

/** A new code, or how long until one can be asked for. */
function Resend({ sentAt, disabled, onPress }: ResendProps) {
  const wait = useCountdown(sentAt, RESEND_AFTER_MS);
  if (wait === 0) return <TextLink label="Send a new code" disabled={disabled} onPress={onPress} />;
  return (
    <Text tone="muted" tabular style={styles.wait}>
      {`New code in ${Math.floor(wait / 60)}:${String(wait % 60).padStart(2, '0')}`}
    </Text>
  );
}

/**
 * The step's action, for the screen's footer: to the email while digits are missing. A whole code
 * checks itself, and Verify is to try again.
 */
export function CodeAction({ step }: StepProps) {
  const [noEmailApp, setNoEmailApp] = useState(false);
  if (step.code.length < CODE_LENGTH) {
    return (
      <>
        {noEmailApp && <ProblemText>No email app opened. Open your email yourself.</ProblemText>}
        <Button
          kind="secondary"
          label="Open email app"
          onPress={() => {
            setNoEmailApp(false);
            openEmailApp().catch(() => setNoEmailApp(true));
          }}
        />
      </>
    );
  }
  return (
    <Button
      kind="primary"
      label="Verify"
      disabled={step.busy === 'resend'}
      loading={step.busy === 'verify'}
      onPress={step.verify}
    />
  );
}

const styles = StyleSheet.create({
  centred: { textAlign: 'center' },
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
