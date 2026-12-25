import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuthGate } from '@/features/auth/AuthGate';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

/** Placeholder Home: replaced by the real one in M3 Task 9 (sign-out moves to Settings). */
export default function HomePlaceholder() {
  const insets = useSafeAreaInsets();
  const { signOut } = useAuthGate();
  return (
    <View style={[styles.screen, { paddingBottom: insets.bottom + tokens.space.xl }]}>
      <View style={styles.message}>
        <Text variant="h1" accessibilityRole="header">
          Your plate is empty
        </Text>
        <Text tone="muted" style={styles.centred}>
          You’re signed in. Your orders will show up here.
        </Text>
      </View>
      <TextLink label="Sign out" onPress={() => void signOut()} />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, paddingHorizontal: tokens.space.xl },
  message: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: tokens.space.sm },
  centred: { textAlign: 'center' },
});
