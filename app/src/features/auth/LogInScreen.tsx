import { router } from 'expo-router';
import { useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { Text } from '@/ui/primitives/Text';
import type { TextFieldInput } from '@/ui/primitives/TextField';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { CodeFlowScreen } from './CodeFlowScreen';
import { ContinueWithGoogle } from './ContinueWithGoogle';
import { EmailField } from './EmailField';
import { googleSignInAvailable } from './google';
import { OtherWay } from './OtherWay';
import { PasswordField } from './PasswordField';
import { EMAIL_PROBLEM } from './problemCopy';
import { useCodeFlow } from './useCodeFlow';

const toWelcome = () => router.dismissTo('/welcome');

/** For whoever has an account: a password, a code by email or Google, and straight to Home. */
export function LogInScreen() {
  const flow = useCodeFlow('login');
  const { email } = flow;
  const { busy, failure } = email;
  const [password, setPassword] = useState('');
  const passwordField = useRef<TextFieldInput>(null);
  const logIn = () => {
    if (password !== '') email.logIn(password);
  };
  return (
    <CodeFlowScreen
      flow={flow}
      onBack={toWelcome}
      as={email.loggedInAs}
      action={
        <>
          <Button
            kind="primary"
            label="Log in"
            disabled={!email.valid || password === '' || (busy !== null && busy !== 'password')}
            loading={busy === 'password'}
            onPress={logIn}
          />
          {googleSignInAvailable && <ContinueWithGoogle step={email} />}
          <OtherWay
            question="New here?"
            label="Create account"
            onPress={() => router.dismissTo('/consent')}
          />
        </>
      }
    >
      <Text variant="h1" weight="bold" accessibilityRole="header">
        Welcome back
      </Text>
      <Text tone="muted" style={styles.lead}>
        Log in to see your orders.
      </Text>
      <View style={styles.fields}>
        <EmailField
          step={email}
          returnKeyType="next"
          onSubmitEditing={() => passwordField.current?.focus()}
        />
        <PasswordField
          inputRef={passwordField}
          label="Password"
          value={password}
          onChangeText={(typed) => {
            if (busy !== null) return;
            setPassword(typed);
            email.clearFailure();
          }}
          onSubmitEditing={logIn}
          returnKeyType="go"
          error={failure?.from === 'password' ? EMAIL_PROBLEM[failure.problem] : undefined}
        />
        <View style={styles.links}>
          <TextLink
            label="Forgot password?"
            role="link"
            disabled={busy !== null}
            onPress={() => router.navigate('/forgot-password')}
          />
          <TextLink label="Use a code instead" disabled={busy !== null} onPress={email.sendCode} />
        </View>
      </View>
    </CodeFlowScreen>
  );
}

const styles = StyleSheet.create({
  lead: { marginTop: tokens.space.xxs, marginBottom: tokens.space.lg },
  fields: { gap: tokens.space.md },
  links: { flexDirection: 'row', flexWrap: 'wrap', columnGap: tokens.space.xs },
});
