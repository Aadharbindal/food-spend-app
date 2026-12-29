import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { leave } from '@/lib/leave';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { CodeFlowScreen } from './CodeFlowScreen';
import { ContinueWithGoogle } from './ContinueWithGoogle';
import { EmailField } from './EmailField';
import { googleSignInAvailable } from './google';
import { OtherWay } from './OtherWay';
import { SendCodeButton } from './SendCodeButton';
import { useCodeFlow } from './useCodeFlow';

/** A new account: Google or an email address, the code from the email, then a name and a password. */
export function SignUpScreen() {
  const flow = useCodeFlow('signup');
  const { email } = flow;
  return (
    <CodeFlowScreen
      flow={flow}
      onBack={leave}
      action={
        <>
          <SendCodeButton step={email} />
          <OtherWay
            question="Have an account?"
            label="Log in"
            onPress={() => router.dismissTo('/log-in')}
          />
        </>
      }
    >
      <Text variant="h1" weight="bold" accessibilityRole="header">
        Create your account
      </Text>
      <Text tone="muted" style={styles.lead}>
        We’ll send a code to check that the email is yours.
      </Text>
      {googleSignInAvailable && (
        <View style={styles.google}>
          <ContinueWithGoogle step={email} />
          <View style={styles.or}>
            <View style={styles.rule} />
            <Text variant="small" tone="muted">
              or with email
            </Text>
            <View style={styles.rule} />
          </View>
        </View>
      )}
      <EmailField step={email} returnKeyType="send" onSubmitEditing={email.sendCode} />
    </CodeFlowScreen>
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
