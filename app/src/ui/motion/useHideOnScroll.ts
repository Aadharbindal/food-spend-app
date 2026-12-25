import { useCallback, useEffect, useRef } from 'react';
import { AccessibilityInfo, type NativeScrollEvent, type NativeSyntheticEvent } from 'react-native';
import { useAnimatedStyle, useSharedValue, withTiming } from 'react-native-reanimated';

import { tokens } from '../tokens';
import { timing } from './presets';
import { useMotionPolicy } from './useMotionPolicy';

/** How far the finger must go one way before the button follows: not at every tremble. */
const SLOP = tokens.space.md;

/**
 * For a button floating over a list: it goes down out of sight by `distance` while the user
 * scrolls down, so it covers nothing being read, and is back on scrolling up or at the top. With
 * Reduce motion on it goes and comes at once. While a screen reader is on it stays: swiping
 * through the list scrolls it, and the button would be gone from what can be reached.
 *
 * Give `onScroll` to the list and `style` to an `Animated.View` around the button.
 */
export function useHideOnScroll(distance: number) {
  const { reduced } = useMotionPolicy();
  const away = useSharedValue(0);
  const hidden = useRef(false);
  const screenReader = useRef(false);
  /** The furthest the list got in the direction that keeps the button as it is. */
  const turn = useRef(0);

  const hide = useCallback(
    (next: boolean) => {
      if (next === hidden.current) return;
      hidden.current = next;
      const to = next ? 1 : 0;
      away.set(reduced ? to : withTiming(to, timing('fast')));
    },
    [away, reduced],
  );

  useEffect(() => {
    let current = true;
    const follow = (on: boolean) => {
      if (!current) return;
      screenReader.current = on;
      if (on) hide(false);
    };
    AccessibilityInfo.isScreenReaderEnabled().then(follow, () => undefined);
    const subscription = AccessibilityInfo.addEventListener('screenReaderChanged', follow);
    return () => {
      current = false;
      subscription.remove();
    };
  }, [hide]);

  const onScroll = useCallback(
    ({ nativeEvent }: NativeSyntheticEvent<NativeScrollEvent>) => {
      const { y } = nativeEvent.contentOffset;
      turn.current = hidden.current ? Math.max(turn.current, y) : Math.min(turn.current, y);
      const moved = Math.abs(y - turn.current) > SLOP;
      if (y > 0 && !moved) return;
      const next = y > 0 && !hidden.current && !screenReader.current;
      turn.current = y;
      hide(next);
    },
    [hide],
  );
  const style = useAnimatedStyle(() => ({ transform: [{ translateY: away.value * distance }] }));
  return { onScroll, style };
}
