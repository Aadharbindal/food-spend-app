import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextField } from '@/ui/primitives/TextField';
import { tokens } from '@/ui/tokens';

import { googleSignInAvailable } from './google';
import { GoogleButton } from './GoogleButton';
import { EMAIL_PROBLEM } from './problemCopy';
import type { EmailStepState } from './useEmailStep';

export type EmailStepProps = {
  step: EmailStepState;
  /** Signed in already; the app is about to open. */
  finishing: boolean;
};

/** Google, or an address to send a code to. */
export function EmailStep({ step, finishing }: EmailStepProps) {
  const { email, busy, failure } = step;
  const googleFailed = failure?.from === 'google';
  return (
    <>
      <Text variant="h1" weight="bold" accessibilityRole="header">
        Sign in
      </Text>
      <Text tone="muted" style={styles.lead}>
        One account for all your invoices.
      </Text>
      {googleSignInAvailable && (
        <View style={styles.google}>
          {googleFailed && (
            <ProblemText>
              Couldn’t sign in with Google. Try again, or use a code by email instead.
            </ProblemText>
          )}
          <GoogleButton
            label={googleFailed ? 'Try Google again' : 'Continue with Google'}
            disabled={busy !== null || finishing}
            onPress={step.google}
          />
          <View style={styles.or}>
            <View style={styles.rule} />
            <Text variant="small" tone="muted">
              or with email
            </Text>
            <View style={styles.rule} />
          </View>
        </View>
      )}
      <TextField
        label="Email"
        error={failure?.from === 'email' ? EMAIL_PROBLEM[failure.problem] : undefined}
        value={email}
        onChangeText={step.change}
        onSubmitEditing={step.sendCode}
        editable={busy === null && !finishing}
        placeholder="you@example.com"
        inputMode="email"
        autoComplete="email"
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType="send"
      />
    </>
  );
}

/** The step's action, for the screen's footer. */
export function EmailAction({ step, finishing }: EmailStepProps) {
  const { busy } = step;
  return (
    <Button
      kind={googleSignInAvailable ? 'secondary' : 'primary'}
      label={busy === 'email' ? 'Sending code' : 'Email me a code'}
      disabled={!step.valid || busy === 'google' || finishing}
      loading={busy === 'email'}
      onPress={step.sendCode}
    />
  );
}

const styles = StyleSheet.create({
  lead: { marginTop: tokens.space.xxs, marginBottom: tokens.space.lg },
  google: { gap: tokens.space.xs },
  or: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    marginVertical: tokens.space.xs,
  },
  rule: { flex: 1, height: tokens.size.hairline, backgroundColor: tokens.color.plateRim },
});
