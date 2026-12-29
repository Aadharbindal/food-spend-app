import { useCallback, useRef, useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';

import { useProfile } from '@/features/account/useProfile';
import { cleanName, NAME_MAX } from '@/lib/profileName';
import { Button } from '@/ui/primitives/Button';
import { Text } from '@/ui/primitives/Text';
import { TextField, type TextFieldInput } from '@/ui/primitives/TextField';
import { TextLink } from '@/ui/primitives/TextLink';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { useHardwareBack } from '@/ui/useHardwareBack';

import { useAuthGate } from './AuthGate';
import { NewPassword } from './NewPassword';
import { usePasswordStep } from './usePasswordStep';

const LOGO = require('../../../assets/visuals/logo.webp');

const WORDS = {
  signup: {
    title: 'Almost there',
    lead: 'A name for your Home, and a password for next time.',
    password: 'Password',
    action: 'Create account',
  },
  reset: {
    title: 'Choose a new password',
    lead: 'Your other phones will be signed out.',
    password: 'New password',
    action: 'Save and log in',
  },
};

export type FinishScreenProps = { use: keyof typeof WORDS; email: string };

/** The code was right: the user is signed in, and chooses the password for next time. */
export function FinishScreen({ use, email }: FinishScreenProps) {
  const { finish } = useAuthGate();
  const { keepName } = useProfile();
  const [name, setName] = useState('');
  const passwordField = useRef<TextFieldInput>(null);
  const words = WORDS[use];
  const done = () => {
    // Also when none was typed, so that nobody asks for it again.
    if (use === 'signup') void keepName(cleanName(name));
    finish();
  };
  const step = usePasswordStep({ email, onDone: done });
  // No way back: the user is signed in.
  useHardwareBack(useCallback(() => undefined, []));
  return (
    <StageScreen
      stage={
        <View style={styles.stage}>
          <Image source={LOGO} style={styles.logo} fadeDuration={0} />
        </View>
      }
      stageLeast={tokens.size.finishLogo}
      footer={
        <>
          <Button
            kind="primary"
            label={words.action}
            disabled={!step.ready}
            loading={step.busy}
            onPress={step.save}
          />
          {/* Never a dead end: they are signed in, and Settings can do this too. */}
          {step.problem !== null && <TextLink label="Do this later" onPress={done} />}
        </>
      }
    >
      <Text variant="h1" weight="bold" accessibilityRole="header">
        {words.title}
      </Text>
      <Text tone="muted" style={styles.lead}>
        {words.lead}
      </Text>
      <View style={styles.fields}>
        {use === 'signup' && (
          <TextField
            label="First name"
            value={name}
            onChangeText={setName}
            maxLength={NAME_MAX}
            autoComplete="name-given"
            autoCapitalize="words"
            returnKeyType="next"
            submitBehavior="submit"
            onSubmitEditing={() => passwordField.current?.focus()}
          />
        )}
        <NewPassword label={words.password} step={step} inputRef={passwordField} />
      </View>
    </StageScreen>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  logo: { height: '100%', maxHeight: tokens.size.orbit.logo, aspectRatio: 1 },
  lead: { marginTop: tokens.space.xxs, marginBottom: tokens.space.lg },
  fields: { gap: tokens.space.md },
});
