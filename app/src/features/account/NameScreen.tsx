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
      <ScrollView
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.content, { paddingTop: insets.top + tokens.space.xxxl }]}
      >
        <Avatar size="large" initial={name === null ? initial : name.charAt(0).toUpperCase()} />
        <View style={styles.words}>
          <Text variant="h1" weight="bold" accessibilityRole="header">
            What should we call you?
          </Text>
          <Text tone="muted">It stays on this phone. You can change it any time.</Text>
        </View>
        <TextField
          label="Your name"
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
  content: { gap: tokens.space.xl, paddingHorizontal: tokens.space.screen },
  words: { gap: tokens.space.xs },
});
