import { useEffect, useState, type ReactNode } from 'react';
import { Modal, Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { spring, timing } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import { GradientFill } from './GradientFill';

export type SheetProps = {
  open: boolean;
  /** Called on the scrim, the Android back button, or by the content's own close action. */
  onClose: () => void;
  children: ReactNode;
};

/** How far (dp) the sheet starts below its resting place; it slides up from off screen. */
const SLIDE_FROM = 600;

/**
 * A bottom sheet over a dimmed scrim (v3 `.sheet`). It slides up with the gentle spring and back
 * down when closed; with Reduce motion on it appears and goes at once.
 */
export function Sheet({ open, onClose, children }: SheetProps) {
  const { reduced } = useMotionPolicy();
  const [mounted, setMounted] = useState(open);
  const shown = useSharedValue(open && reduced ? 1 : 0);

  // Mount as soon as it opens; unmount at once under Reduce motion, otherwise after sliding out.
  if (open && !mounted) setMounted(true);
  if (!open && mounted && reduced) setMounted(false);

  useEffect(() => {
    if (!mounted) return;
    cancelAnimation(shown);
    if (reduced) {
      shown.value = open ? 1 : 0;
      return;
    }
    if (open) {
      shown.value = withSpring(1, spring('gentle'));
    } else {
      shown.value = withTiming(0, timing('base'), (finished) => {
        if (finished) scheduleOnRN(setMounted, false);
      });
    }
  }, [open, mounted, reduced, shown]);

  const scrim = useAnimatedStyle(() => ({ opacity: shown.value }));
  const panel = useAnimatedStyle(() => ({
    transform: [{ translateY: (1 - shown.value) * SLIDE_FROM }],
  }));

  return (
    <Modal
      visible={mounted}
      transparent
      animationType="none"
      statusBarTranslucent
      navigationBarTranslucent
      onRequestClose={onClose}
    >
      <Animated.View style={[StyleSheet.absoluteFill, styles.scrim, scrim]}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel="Close"
        />
      </Animated.View>
      <Animated.View style={[styles.sheet, panel]}>
        <GradientFill colors={[tokens.color.sheetFrom, tokens.color.sheetTo]} />
        <View style={styles.grabber} />
        {children}
      </Animated.View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  scrim: { backgroundColor: alpha(tokens.color.black, 0.62) },
  sheet: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    overflow: 'hidden',
    borderTopLeftRadius: tokens.radius.sheet,
    borderTopRightRadius: tokens.radius.sheet,
    borderTopWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.white, 0.1),
    paddingTop: tokens.space.sm,
    paddingHorizontal: tokens.space.lg,
    paddingBottom: tokens.space.xxl,
  },
  grabber: {
    alignSelf: 'center',
    width: tokens.size.grabber.width,
    height: tokens.size.grabber.height,
    borderRadius: tokens.radius.xs,
    backgroundColor: tokens.color.grabber,
    marginBottom: tokens.space.md,
  },
});
