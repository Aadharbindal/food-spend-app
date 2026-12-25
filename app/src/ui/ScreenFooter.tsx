import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { tokens } from './tokens';
import { useKeyboardVisible } from './useKeyboardVisible';

/**
 * Where a screen's primary action sits (spec 5.3): pinned above the navigation bar, or above the
 * keyboard while typing, with everything else scrolling behind it.
 */
export function ScreenFooter({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const typing = useKeyboardVisible();
  return (
    <View
      testID="screen-footer"
      style={[
        styles.footer,
        // The keyboard covers the navigation bar.
        { paddingBottom: typing ? tokens.space.md : insets.bottom + tokens.space.xl },
      ]}
    >
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  footer: {
    gap: tokens.space.xs,
    paddingTop: tokens.space.sm,
    paddingHorizontal: tokens.space.xl,
    backgroundColor: tokens.color.ink,
  },
});
