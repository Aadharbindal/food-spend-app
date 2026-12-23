import { StyleSheet, Text, View } from 'react-native';

import { tokens } from '@/ui/tokens';

/**
 * Placeholder start screen: the app's name in Geist on the app background, to prove the
 * build, the font and the tokens. Replaced by the onboarding and Home routes (M3 Task 8).
 */
export default function Index() {
  return (
    <View style={styles.screen}>
      <Text accessibilityRole="header" style={styles.wordmark}>
        Thaali
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: tokens.color.ink,
  },
  wordmark: {
    ...tokens.size.h1,
    fontFamily: tokens.font.family,
    fontWeight: tokens.font.weight.extrabold,
    color: tokens.color.bone,
  },
});
