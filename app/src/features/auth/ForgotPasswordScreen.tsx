import { router } from 'expo-router';
import { StyleSheet } from 'react-native';

import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { CodeFlowScreen } from './CodeFlowScreen';
import { EmailField } from './EmailField';
import { SendCodeButton } from './SendCodeButton';
import { useCodeFlow } from './useCodeFlow';

const toLogIn = () => router.dismissTo('/log-in');

/** A code to the address instead of the password, then a new password. */
export function ForgotPasswordScreen() {
  const flow = useCodeFlow('reset');
  const { email } = flow;
  return (
    <CodeFlowScreen flow={flow} onBack={toLogIn} action={<SendCodeButton step={email} />}>
      <Text variant="h1" weight="bold" accessibilityRole="header">
        Forgot your password?
      </Text>
      <Text tone="muted" style={styles.lead}>
        We’ll email you a code. Then you choose a new one.
      </Text>
      <EmailField step={email} returnKeyType="send" onSubmitEditing={email.sendCode} />
    </CodeFlowScreen>
  );
}

const styles = StyleSheet.create({
  lead: { marginTop: tokens.space.xxs, marginBottom: tokens.space.lg },
});
