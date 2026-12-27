import { useState } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { cleanName, NAME_MAX } from '@/lib/profileName';
import { Avatar } from '@/ui/primitives/Avatar';
import { Button } from '@/ui/primitives/Button';
import { Glow } from '@/ui/primitives/Glow';
import { Text } from '@/ui/primitives/Text';
import { TextField } from '@/ui/primitives/TextField';
import { TextLink } from '@/ui/primitives/TextLink';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { StepHeader } from '@/ui/StepHeader';
import { tokens } from '@/ui/tokens';

import { useProfile } from './useProfile';

/** Asked once, before the tabs open for the first time. */
export function NameScreen() {
  const insets = useSafeAreaInsets();
  const { initial, keepName } = useProfile();
  const [typed, setTyped] = useState('');
  const name = cleanName(typed);
  const save = () => {
    if (name !== null) void keepName(name);
  };
  return (
    <KeyboardAvoidingView behavior="padding" style={styles.screen}>
      <Glow />
      <View style={{ paddingTop: insets.top }}>
        {/* No way back: the user is signed in. */}
        <StepHeader step={3} />
      </View>
      <ScrollView
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.content}
      >
        <Avatar size="large" initial={name === null ? initial : name.charAt(0).toUpperCase()} />
        <View style={styles.words}>
          {/* One line for the greeting, however long the name: the field below must stay in view. */}
          <Text
            variant="h1"
            weight="bold"
            accessibilityRole="header"
            numberOfLines={name === null ? undefined : 1}
            style={styles.centred}
          >
            {name === null ? 'What should we call you?' : `Nice to meet you, ${name}`}
          </Text>
          <Text tone="muted" style={styles.centred}>
            Your name stays on this phone.
          </Text>
        </View>
        <TextField
          label="Your name"
          titled
          value={typed}
          onChangeText={setTyped}
          maxLength={NAME_MAX}
          autoComplete="name-given"
          autoCapitalize="words"
          returnKeyType="done"
          onSubmitEditing={save}
        />
      </ScrollView>
      <ScreenFooter>
        <Button kind="primary" label="Continue" disabled={name === null} onPress={save} />
        <TextLink label="Skip for now" onPress={() => void keepName(null)} />
      </ScreenFooter>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: {
    gap: tokens.space.lg,
    paddingTop: tokens.space.md,
    paddingHorizontal: tokens.space.screen,
  },
  centred: { textAlign: 'center' },
  words: { gap: tokens.space.xs },
});
