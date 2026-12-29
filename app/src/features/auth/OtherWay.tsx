import { Pressable, StyleSheet } from 'react-native';

import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

export type OtherWayProps = { question: string; label: string; onPress: () => void };

/** From signing up to logging in and back: "Have an account? Log in". */
export function OtherWay({ question, label, onPress }: OtherWayProps) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="link"
      accessibilityLabel={`${question} ${label}`}
      style={(state) => [styles.row, dimmed(state)]}
    >
      <Text tone="muted" style={styles.words}>
        {question}{' '}
        <Text weight="semibold" tone="bone">
          {label}
        </Text>
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { minHeight: tokens.size.touchTarget, justifyContent: 'center' },
  words: { textAlign: 'center' },
});
