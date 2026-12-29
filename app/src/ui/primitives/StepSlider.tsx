import { useCallback, useEffect, useRef } from 'react';
import {
  Pressable,
  StyleSheet,
  View,
  type AccessibilityActionEvent,
  type GestureResponderEvent,
} from 'react-native';
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { tick } from '../haptics';
import { spring, timing } from '../motion/presets';
import { useHorizontalPan } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { GradientFill, HORIZONTAL } from './GradientFill';
import { SliderKnob } from './SliderKnob';

export type StepSliderProps = {
  /** From 0 to `max`, in whole steps. */
  value: number;
  max: number;
  onChange: (value: number) => void;
  /** What it sets, for screen readers. */
  label: string;
  valueText: string;
  /** With many small steps: it ticks, and moves for a screen reader, by this many. */
  stride?: number;
};

const { track, thumb } = tokens.size.slider;

/**
 * A slider with whole steps. The knob stays under the finger and comes to rest on a step when it is
 * let go; scrolling past it changes nothing.
 */
export function StepSlider({
  value,
  max,
  onChange,
  label,
  valueText,
  stride = 1,
}: StepSliderProps) {
  const { reduced } = useMotionPolicy();
  const [{ width }, onLayout] = useLayoutSize();
  const way = Math.max(0, width - thumb);
  // Also for touches that arrive before the next render.
  const current = useRef(value);
  // Not the callback itself: the drag's own callbacks have to stay the same while its screen renders
  // again and again under the finger, or the drag is lost.
  const changed = useRef(onChange);
  useEffect(() => {
    current.current = value;
    changed.current = onChange;
  }, [value, onChange]);

  const place = useSharedValue(value / max);
  const lift = useSharedValue(0);
  /** Where on the way the knob was when the finger took it; null while nobody holds it. */
  const taken = useRef<number | null>(null);

  const set = useCallback(
    (next: number) => {
      const step = Math.max(0, Math.min(max, next));
      const before = current.current;
      if (step === before) return;
      current.current = step;
      if (Math.floor(step / stride) !== Math.floor(before / stride)) tick();
      changed.current(step);
    },
    [max, stride],
  );
  const rest = useCallback(
    (step: number) => place.set(reduced ? step / max : withTiming(step / max, timing('fast'))),
    [place, max, reduced],
  );
  const raise = useCallback(
    (up: boolean) => {
      const to = up ? 1 : 0;
      lift.set(reduced ? to : withSpring(to, spring('gentle')));
    },
    [lift, reduced],
  );
  useEffect(() => {
    if (taken.current === null) rest(value);
  }, [value, rest]);

  const drag = useCallback(
    (x: number, moved: number) => {
      if (way === 0) return;
      if (taken.current === null) {
        const knob = (current.current / max) * way;
        const landed = x - moved - thumb / 2;
        // Taken by its edge, the knob does not jump; elsewhere it comes to the finger.
        taken.current = Math.abs(landed - knob) <= thumb ? knob : landed;
        raise(true);
      }
      const part = Math.max(0, Math.min(1, (taken.current + moved) / way));
      place.set(part);
      set(Math.round(part * max));
    },
    [way, max, place, raise, set],
  );
  const letGo = useCallback(() => {
    taken.current = null;
    raise(false);
    rest(current.current);
  }, [raise, rest]);
  const handlers = useHorizontalPan({ onMove: drag, onEnd: letGo });

  const press = ({ nativeEvent }: GestureResponderEvent) => {
    if (way > 0) set(Math.round(((nativeEvent.locationX - thumb / 2) / way) * max));
  };
  const step = ({ nativeEvent }: AccessibilityActionEvent) =>
    set(current.current + (nativeEvent.actionName === 'increment' ? stride : -stride));

  const moved = useAnimatedStyle(() => ({ transform: [{ translateX: place.value * way }] }));
  const filled = useAnimatedStyle(() => ({ width: place.value * way + thumb / 2 }));

  return (
    // Around the press, not in it: once a press has the touch, only what is around it is asked
    // whether the finger is dragging.
    <View {...handlers}>
      <Pressable
        testID="step-slider"
        style={styles.area}
        onPress={press}
        onPressIn={() => raise(true)}
        // A drag takes the touch from the press, which then ends; the knob is still held.
        onPressOut={() => raise(taken.current !== null)}
        onLayout={onLayout}
        accessibilityRole="adjustable"
        accessibilityLabel={label}
        accessibilityValue={{ text: valueText }}
        accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
        onAccessibilityAction={step}
      >
        {/* Nothing in it takes a touch, so a finger's position is always the one in here. */}
        <View style={styles.track} pointerEvents="none">
          <Animated.View style={[styles.fill, filled]}>
            <GradientFill
              colors={[tokens.color.emeraldDeep, tokens.color.emeraldLight]}
              direction={HORIZONTAL}
            />
            <View style={styles.gloss} />
          </Animated.View>
        </View>
        <Animated.View testID="slider-knob" style={[styles.thumb, moved]} pointerEvents="none">
          <SliderKnob lift={lift} />
        </Animated.View>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  area: { height: tokens.size.touchTarget, justifyContent: 'center' },
  track: {
    height: track,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
    backgroundColor: tokens.color.skeletonHighlight,
    // A groove: shade under its upper edge, light on its lower one.
    boxShadow: `inset 0 1.5px 3px ${alpha(tokens.color.black, 0.65)}, 0 1px 0 ${alpha(tokens.color.white, 0.08)}`,
  },
  fill: { height: track, borderRadius: tokens.radius.pill, overflow: 'hidden' },
  gloss: {
    height: track * 0.36,
    marginTop: track * 0.14,
    marginHorizontal: track / 2,
    borderRadius: tokens.radius.pill,
    backgroundColor: alpha(tokens.color.white, 0.32),
  },
  thumb: { position: 'absolute' },
});
