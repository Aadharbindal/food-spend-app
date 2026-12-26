import type { ReactNode } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, View } from 'react-native';
import Animated from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useGlide } from './motion/presets';
import { ScreenFooter } from './ScreenFooter';
import { tokens } from './tokens';
import { useKeyboardVisible } from './useKeyboardVisible';

export type StageScreenProps = {
  /** The visual at the top, edge to edge. It has to fill the space it gets. */
  stage: ReactNode;
  /** The least height the visual is given (dp). */
  stageLeast: number;
  /** A notice above everything, e.g. "Offline". */
  banner?: ReactNode;
  /** The primary action, pinned at the bottom. */
  footer: ReactNode;
  children: ReactNode;
};

/**
 * The onboarding layout: a visual on top, the words under it, the action pinned at the bottom. The
 * visual gets the room the words leave: on a short screen or with large text it gives up height
 * first, and only then does the screen scroll.
 * While the keyboard is up the visual makes way, so the field and what it says stay in view.
 */
export function StageScreen({ stage, stageLeast, banner, footer, children }: StageScreenProps) {
  const insets = useSafeAreaInsets();
  const typing = useKeyboardVisible();
  const glide = useGlide();
  return (
    <KeyboardAvoidingView behavior="padding" style={styles.screen}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        testID="screen-scroll"
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[styles.content, { paddingTop: insets.top }]}
      >
        {banner && <View style={styles.banner}>{banner}</View>}
        <Animated.View
          layout={glide}
          testID="stage"
          style={typing ? styles.away : [styles.stage, { minHeight: stageLeast }]}
        >
          <View style={!typing && StyleSheet.absoluteFill}>{stage}</View>
        </Animated.View>
        <Animated.View layout={glide} style={styles.body}>
          {children}
        </Animated.View>
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: { flexGrow: 1 },
  /**
   * Takes whatever the words leave. The visual fills it from outside the layout: the scrolling content would otherwise be as tall as the full visual.
   */
  stage: { flexGrow: 1 },
  /**
   * Just above the screen. Kept mounted, so the visual need not be built again when the keyboard
   * goes; not `display: 'none'`, which its clock cannot measure, so it would go on drawing.
   */
  away: { position: 'absolute', left: 0, right: 0, bottom: '100%' },
  banner: { paddingHorizontal: tokens.space.screen, paddingTop: tokens.space.sm },
  body: { paddingHorizontal: tokens.space.screen, paddingTop: tokens.space.md },
});
