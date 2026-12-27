import type { ReactNode } from 'react';
import { StyleSheet } from 'react-native';
import Animated from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useGlide } from './motion/presets';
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
    <Animated.View
      layout={useGlide()}
      testID="screen-footer"
      style={[
        styles.footer,
        // The keyboard covers the navigation bar.
        { paddingBottom: typing ? tokens.space.md : insets.bottom + tokens.space.xl },
      ]}
    >
      {children}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  footer: {
    gap: tokens.space.xs,
    paddingTop: tokens.space.md,
    paddingHorizontal: tokens.space.screen,
    backgroundColor: tokens.color.ink,
  },
});
