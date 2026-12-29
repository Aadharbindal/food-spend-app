import { useIsFocused } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  BackHandler,
  KeyboardAvoidingView,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  useWindowDimensions,
} from 'react-native';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { scheduleOnRN } from 'react-native-worklets';

import { spring, timing } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useSheetDrag } from '../motion/useSheetDrag';
import { alpha, tokens } from '../tokens';
import { useKeyboardVisible } from '../useKeyboardVisible';
import { useLayoutSize } from '../useLayoutSize';
import { GradientFill } from './GradientFill';

export type SheetProps = {
  open: boolean;
  /** Called on the scrim, on a pull down, the Android back button, or by the content's own close action. */
  onClose: () => void;
  children: ReactNode;
};

/**
 * A bottom sheet over a dimmed scrim (v3 `.sheet`). It slides up with the gentle spring and back
 * down when closed; with Reduce motion on it appears and goes at once. Content taller than the
 * screen scrolls, and the sheet stands on the keyboard while typing. A finger can pull it down from
 * anywhere on it: it follows, and closes when let go far enough down.
 *
 * It is drawn inside the screen, not in a `Modal`: a Modal is a window of its own, which hears
 * nothing of the keyboard and would cover the consent screen. So render it last in a view that
 * fills the screen, with what is behind it hidden from screen readers while it is open.
 */
export function Sheet({ open, onClose, children }: SheetProps) {
  const { reduced } = useMotionPolicy();
  const insets = useSafeAreaInsets();
  const typing = useKeyboardVisible();
  const focused = useIsFocused();
  const { height: windowHeight } = useWindowDimensions();
  // The sheet slides up from just below the screen: its own height once measured, the window's
  // before that, so no part of it shows on the first frame.
  const [{ height: sheetHeight }, onSheetLayout] = useLayoutSize();
  const slideFrom = sheetHeight > 0 ? sheetHeight : windowHeight;
  const [mounted, setMounted] = useState(open);
  const shown = useSharedValue(open && reduced ? 1 : 0);
  // Counts the pulls that asked to close: one that is refused brings the sheet back up.
  const [asked, setAsked] = useState(0);
  // A pull that closes sends it down at once: the render that closes it can be a moment late.
  const leaving = useRef(false);
  const slideOut = useCallback(() => {
    shown.set(
      withTiming(0, timing('base'), (finished) => {
        if (finished) scheduleOnRN(setMounted, false);
      }),
    );
  }, [shown]);

  // Mount as soon as it opens; unmount at once under Reduce motion, otherwise after sliding out.
  if (open && !mounted) setMounted(true);
  if (!open && mounted && reduced) setMounted(false);

  useEffect(() => {
    if (!mounted) return;
    const alreadyLeaving = leaving.current;
    leaving.current = false;
    if (!open && alreadyLeaving) return;
    cancelAnimation(shown);
    if (reduced) {
      shown.set(open ? 1 : 0);
      return;
    }
    if (open) {
      shown.set(withSpring(1, spring('gentle')));
    } else {
      slideOut();
    }
  }, [open, mounted, reduced, shown, asked, slideOut]);

  // Android's back button closes the sheet before it leaves the screen.
  useEffect(() => {
    if (!open || !focused) return;
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => {
      onClose();
      return true;
    });
    return () => subscription.remove();
  }, [open, focused, onClose]);

  // Kept, so that a new render does not end a pull.
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  }, [onClose]);
  const settle = useCallback(() => {
    shown.set(reduced ? 1 : withSpring(1, spring('gentle')));
  }, [reduced, shown]);
  const { handlers, onScroll } = useSheetDrag(
    slideFrom,
    useMemo(
      () => ({
        onDrag: (down: number) => {
          cancelAnimation(shown);
          shown.set(1 - down / slideFrom);
        },
        onDrop: (closes: boolean) => {
          if (!closes) return settle();
          if (!reduced) {
            leaving.current = true;
            slideOut();
          }
          close.current();
          setAsked((times) => times + 1);
        },
      }),
      [shown, slideFrom, settle, reduced, slideOut],
    ),
  );

  const scrim = useAnimatedStyle(() => ({ opacity: shown.value }));
  const panel = useAnimatedStyle(() => ({
    transform: [{ translateY: (1 - shown.value) * slideFrom }],
  }));

  if (!mounted) return null;
  return (
    <KeyboardAvoidingView
      behavior="padding"
      accessibilityViewIsModal
      style={[styles.window, { paddingTop: insets.top + tokens.space.xl }]}
    >
      <Animated.View style={[StyleSheet.absoluteFill, styles.scrim, scrim]}>
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel="Close"
        />
      </Animated.View>
      <Animated.View
        testID="sheet-panel"
        onLayout={onSheetLayout}
        {...handlers}
        style={[styles.sheet, panel]}
      >
        <GradientFill colors={[tokens.color.sheetFrom, tokens.color.sheetTo]} />
        <View style={styles.grabber} />
        <ScrollView
          testID="sheet-content"
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
          overScrollMode="never"
          onScroll={onScroll}
          scrollEventThrottle={16}
          style={styles.scroll}
          contentContainerStyle={[
            styles.content,
            // Above the navigation bar, which the keyboard covers.
            { paddingBottom: typing ? tokens.space.md : insets.bottom + tokens.space.xxl },
          ]}
        >
          {children}
        </ScrollView>
      </Animated.View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  scrim: { backgroundColor: alpha(tokens.color.black, 0.62) },
  window: { ...StyleSheet.absoluteFill, justifyContent: 'flex-end' },
  /** As tall as its content, up to the room there is. */
  scroll: { flexGrow: 0, flexShrink: 1 },
  /** The margins are in here, so that scrolling does not cut a button's glow off. */
  content: { paddingHorizontal: tokens.space.screen },
  sheet: {
    flexShrink: 1,
    overflow: 'hidden',
    borderTopLeftRadius: tokens.radius.sheet,
    borderTopRightRadius: tokens.radius.sheet,
    borderTopWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.white, 0.1),
    paddingTop: tokens.space.sm,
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
