import { useEffect } from 'react';
import { StyleSheet } from 'react-native';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withTiming,
} from 'react-native-reanimated';

import { useMotionPolicy } from '@/ui/motion/useMotionPolicy';
import { tokens } from '@/ui/tokens';

const { caret } = tokens.motion;
const AT_ONCE = { duration: 0 };

/** The blinking bar in the box the next digit goes in; the real field is invisible. */
export function Caret() {
  const { reduced } = useMotionPolicy();
  const shown = useSharedValue(1);
  useEffect(() => {
    if (reduced) return;
    shown.set(
      withRepeat(
        withSequence(
          withDelay(caret, withTiming(0, AT_ONCE)),
          withDelay(caret, withTiming(1, AT_ONCE)),
        ),
        -1,
      ),
    );
    return () => {
      cancelAnimation(shown);
      shown.set(1);
    };
  }, [reduced, shown]);
  const blink = useAnimatedStyle(() => ({ opacity: shown.value }));
  return <Animated.View testID="caret" style={[styles.caret, blink]} />;
}

const styles = StyleSheet.create({
  caret: {
    position: 'absolute',
    ...tokens.size.caret,
    borderRadius: tokens.radius.pill,
    backgroundColor: tokens.color.emerald,
  },
});
