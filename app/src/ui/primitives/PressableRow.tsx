import type { ReactNode } from 'react';
import {
  Pressable,
  StyleSheet,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from 'react-native-reanimated';

import { timing } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';

export type PressableRowProps = Omit<PressableProps, 'children' | 'style'> & {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
  /** The row's own padding goes to the edges of the screen: the light then stays inside it. */
  edgeToEdge?: boolean;
};

/** A scroll that starts on a row does not light it up (ms). */
const PRESS_DELAY = 60;

/**
 * A row to press. Under a finger it lights up as one rounded shape that reaches past the text on
 * both sides, so no word touches its edge.
 */
export function PressableRow({
  children,
  style,
  edgeToEdge = false,
  ...pressable
}: PressableRowProps) {
  const { reduced } = useMotionPolicy();
  const lit = useSharedValue(0);
  const light = (to: number) => () => {
    lit.value = reduced ? to : withTiming(to, timing(to === 1 ? 'instant' : 'fast'));
  };
  const shown = useAnimatedStyle(() => ({ opacity: lit.value }));
  return (
    <Pressable
      {...pressable}
      unstable_pressDelay={PRESS_DELAY}
      onPressIn={light(1)}
      onPressOut={light(0)}
      style={style}
    >
      <Animated.View
        testID="row-light"
        pointerEvents="none"
        style={[styles.light, edgeToEdge ? styles.inside : styles.past, shown]}
      />
      {children}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  light: {
    position: 'absolute',
    top: tokens.space.xxs / 2,
    bottom: tokens.space.xxs / 2,
    borderRadius: tokens.radius.md,
    backgroundColor: alpha(tokens.color.white, 0.07),
  },
  past: { left: -tokens.space.xs, right: -tokens.space.xs },
  inside: { left: tokens.space.xxs, right: tokens.space.xxs },
});
