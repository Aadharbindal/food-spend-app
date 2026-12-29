import { useState } from 'react';
import { ScrollView, StyleSheet, View, KeyboardAvoidingView } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuthGate } from '@/features/auth/AuthGate';
import { CodeAction, CodeStep } from '@/features/auth/CodeStep';
import { NewPassword } from '@/features/auth/NewPassword';
import { EMAIL_PROBLEM } from '@/features/auth/problemCopy';
import { SendCodeButton } from '@/features/auth/SendCodeButton';
import { useCodeStep } from '@/features/auth/useCodeStep';
import { useEmailStep } from '@/features/auth/useEmailStep';
import { usePasswordStep } from '@/features/auth/usePasswordStep';
import { leave } from '@/lib/leave';
import { BackHeader } from '@/ui/BackHeader';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { tokens } from '@/ui/tokens';

import { useAccount } from './queries';

/** "Set a password" and "Change password" in Settings. */
export function PasswordScreen() {
  const insets = useSafeAreaInsets();
  const account = useAccount().data;
  return (
    <KeyboardAvoidingView behavior="padding" style={[styles.screen, { paddingTop: insets.top }]}>
      <BackHeader onBack={leave} />
      {account?.email != null && (
        <Steps email={account.email} title={passwordTitle(account.hasPassword)} />
      )}
    </KeyboardAvoidingView>
  );
}

export const passwordTitle = (hasPassword: boolean): string =>
  hasPassword ? 'Change password' : 'Set a password';

/** A code first, whoever holds the phone: the service takes a new password only after one. */
function Steps({ email, title }: { email: string; title: string }) {
  const { sentCode, setSentCode, signOut } = useAuthGate();
  const sent = sentCode?.for === 'change' && sentCode.to === email ? sentCode : null;
  const [confirmed, setConfirmed] = useState(false);
  const [offline, setOffline] = useState(false);
  const steps = {
    use: 'change' as const,
    onCodeSent: (to: string) => setSentCode({ to, at: Date.now(), for: 'change' }),
    onOffline: setOffline,
    again: {
      as: email,
      onSignedIn: () => {
        setSentCode(null);
        setConfirmed(true);
      },
      onGone: () => void signOut({ deleted: true }),
    },
  };
  const start = useEmailStep({ initial: email, reopenCode: () => false, ...steps });
  const code = useCodeStep({ sent, ...steps });
  const step = usePasswordStep({ email, onDone: leave });

  const at = confirmed ? 'password' : sent === null ? 'start' : 'code';
  const footer = {
    start: <SendCodeButton step={start} />,
    code: <CodeAction step={code} />,
    password: (
      <Button
        kind="primary"
        label="Save password"
        disabled={!step.ready}
        loading={step.busy}
        onPress={step.save}
      />
    ),
  }[at];
  return (
    <>
      <ScrollView
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.body}
      >
        {at === 'code' && sent !== null ? (
          <View>
            <CodeStep step={code} sent={sent} />
          </View>
        ) : (
          <View>
            <Text variant="h1" weight="bold" accessibilityRole="header">
              {title}
            </Text>
            <Text tone="muted" style={styles.lead}>
              {at === 'start' ? (
                <>
                  First a code to <Text weight="semibold">{email}</Text>, to check that it’s you.
                </>
              ) : (
                'Your other phones will be signed out.'
              )}
            </Text>
          </View>
        )}
        {at === 'password' && <NewPassword label="New password" step={step} />}
        {start.failure && <ProblemText>{EMAIL_PROBLEM[start.failure.problem]}</ProblemText>}
        {offline && <ProblemText>{EMAIL_PROBLEM.network}</ProblemText>}
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  body: {
    gap: tokens.space.lg,
    paddingTop: tokens.space.md,
    paddingHorizontal: tokens.space.screen,
    paddingBottom: tokens.space.xl,
  },
  lead: { marginTop: tokens.space.xxs },
});
