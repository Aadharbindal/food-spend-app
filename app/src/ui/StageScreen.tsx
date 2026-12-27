import type { ReactNode } from 'react';
import {
  KeyboardAvoidingView,
  ScrollView,
  StyleSheet,
  useWindowDimensions,
  View,
} from 'react-native';
import Animated from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useGlide } from './motion/presets';
import { Glow } from './primitives/Glow';
import { ScreenFooter } from './ScreenFooter';
import { tokens } from './tokens';
import { useKeyboardVisible } from './useKeyboardVisible';

export type StageScreenProps = {
  /** The visual at the top, edge to edge. It has to fill the space it gets. */
  stage: ReactNode;
  /** The least height the visual is given (dp). */
  stageLeast: number;
  /** The visual's height while the keyboard is up, where the window has room. Without it, it goes. */
  stageTyping?: number;
  /** Pinned at the top: the app's name, or the way back and the steps. */
  header?: ReactNode;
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
 * While the keyboard is up the visual makes way or gets small, so the field and what it says stay in
 * view.
 */
export function StageScreen({
  stage,
  stageLeast,
  stageTyping,
  header,
  banner,
  footer,
  children,
}: StageScreenProps) {
  const insets = useSafeAreaInsets();
  const typing = useKeyboardVisible();
  const glide = useGlide();
  const window = useWindowDimensions();
  const roomy = window.height >= room.window && window.fontScale <= room.fontScale;
  const away = typing && !(stageTyping !== undefined && roomy);
  return (
    <KeyboardAvoidingView behavior="padding" style={styles.screen}>
      <Glow />
      <View style={{ paddingTop: insets.top }}>{header}</View>
      <ScrollView
        showsVerticalScrollIndicator={false}
        testID="screen-scroll"
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.content}
      >
        {banner && <View style={styles.banner}>{banner}</View>}
        <Animated.View
          layout={glide}
          testID="stage"
          style={
            away
              ? styles.away
              : typing
                ? { height: stageTyping }
                : [styles.stage, { minHeight: stageLeast }]
          }
        >
          <View style={!away && StyleSheet.absoluteFill}>{stage}</View>
        </Animated.View>
        <Animated.View layout={glide} style={styles.body}>
          {children}
        </Animated.View>
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </KeyboardAvoidingView>
  );
}

const room = tokens.size.typingStage;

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
