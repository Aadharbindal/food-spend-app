import type { ReactNode } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ScreenFooter } from './ScreenFooter';
import { tokens } from './tokens';
import { useKeyboardVisible } from './useKeyboardVisible';

export type StageScreenProps = {
  /** The visual at the top, edge to edge. It has to shrink with the space it gets. */
  stage: ReactNode;
  /** The visual's full height and the least it shrinks to (dp). */
  stageHeight: { height: number; least: number };
  /** A notice above everything, e.g. "Offline". */
  banner?: ReactNode;
  /** The primary action, pinned at the bottom. */
  footer: ReactNode;
  children: ReactNode;
};

/**
 * The onboarding layout: a visual on top, the words under it, the action pinned at the bottom. On
 * a short screen or with large text the visual gives up height first; only then does it scroll.
 * While the keyboard is up the visual makes way, so the field and what it says stay in view.
 */
export function StageScreen({
  stage,
  stageHeight: { height, least },
  banner,
  footer,
  children,
}: StageScreenProps) {
  const insets = useSafeAreaInsets();
  const typing = useKeyboardVisible();
  return (
    <KeyboardAvoidingView behavior="padding" style={styles.screen}>
      <ScrollView
        testID="screen-scroll"
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[
          styles.content,
          !typing && styles.apart,
          { paddingTop: insets.top },
        ]}
      >
        {banner && <View style={styles.banner}>{banner}</View>}
        <View
          testID="stage"
          style={typing ? styles.away : [styles.stage, { flexBasis: least, maxHeight: height }]}
        >
          {stage}
        </View>
        <View style={styles.body}>{children}</View>
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: { flexGrow: 1 },
  apart: { justifyContent: 'space-between' },
  /** Takes whatever the words leave, between its least and its full height. */
  stage: { flexGrow: 1 },
  /**
   * Just above the screen. Kept mounted, so the visual need not be built again when the keyboard
   * goes; not `display: 'none'`, which its clock cannot measure, so it would go on drawing.
   */
  away: { position: 'absolute', left: 0, right: 0, bottom: '100%' },
  banner: { paddingHorizontal: tokens.space.xl, paddingTop: tokens.space.sm },
  body: { paddingHorizontal: tokens.space.xl, paddingTop: tokens.space.md },
});
