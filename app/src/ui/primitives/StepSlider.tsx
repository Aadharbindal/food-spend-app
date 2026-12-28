import { useCallback, useEffect, useRef } from 'react';
import {
  Pressable,
  StyleSheet,
  View,
  type AccessibilityActionEvent,
  type GestureResponderEvent,
} from 'react-native';
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from 'react-native-reanimated';

import { tick } from '../haptics';
import { timing } from '../motion/presets';
import { useHorizontalPan } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { shadow, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { GradientFill, HORIZONTAL } from './GradientFill';

export type StepSliderProps = {
  /** From 0 to `max`, in whole steps. */
  value: number;
  max: number;
  onChange: (value: number) => void;
  /** What it sets, for screen readers. */
  label: string;
  valueText: string;
};

const { track, thumb, core } = tokens.size.slider;

/** A slider with a few whole steps; it ticks at each, and scrolling past it changes nothing. */
export function StepSlider({ value, max, onChange, label, valueText }: StepSliderProps) {
  const { reduced } = useMotionPolicy();
  const [{ width }, onLayout] = useLayoutSize();
  const way = Math.max(0, width - thumb);
  // Also for touches that arrive before the next render.
  const current = useRef(value);
  useEffect(() => {
    current.current = value;
  }, [value]);

  const set = useCallback(
    (next: number) => {
      const step = Math.max(0, Math.min(max, next));
      if (step === current.current) return;
      current.current = step;
      tick();
      onChange(step);
    },
    [max, onChange],
  );
  const slideTo = useCallback(
    (x: number) => {
      if (way > 0) set(Math.round(((x - thumb / 2) / way) * max));
    },
    [set, way, max],
  );
  const handlers = useHorizontalPan({ onMove: slideTo, onEnd: NOTHING });
  const step = ({ nativeEvent }: AccessibilityActionEvent) =>
    set(current.current + (nativeEvent.actionName === 'increment' ? 1 : -1));

  const place = useSharedValue(value / max);
  useEffect(() => {
    place.value = reduced ? value / max : withTiming(value / max, timing('fast'));
  }, [value, max, reduced, place]);
  const moved = useAnimatedStyle(() => ({ transform: [{ translateX: place.value * way }] }));
  const filled = useAnimatedStyle(() => ({ width: place.value * way + thumb / 2 }));

  return (
    <Pressable
      testID="step-slider"
      onPress={({ nativeEvent }: GestureResponderEvent) => slideTo(nativeEvent.locationX)}
      onLayout={onLayout}
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ text: valueText }}
      accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={step}
    >
      {/* The handlers' positions are those in this view: nothing in it takes a touch. */}
      <View style={styles.area} {...handlers}>
        <View style={styles.track} pointerEvents="none">
          <Animated.View style={[styles.fill, filled]}>
            <GradientFill
              colors={[tokens.color.emeraldDeep, tokens.color.emeraldLight]}
              direction={HORIZONTAL}
            />
          </Animated.View>
        </View>
        <Animated.View style={[styles.thumb, moved]} pointerEvents="none">
          <View style={styles.core} />
        </Animated.View>
      </View>
    </Pressable>
  );
}

const NOTHING = () => undefined;

const styles = StyleSheet.create({
  area: { height: tokens.size.touchTarget, justifyContent: 'center' },
  track: {
    height: track,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
    backgroundColor: tokens.color.skeletonHighlight,
  },
  fill: { height: track },
  thumb: {
    position: 'absolute',
    alignItems: 'center',
    justifyContent: 'center',
    width: thumb,
    height: thumb,
    borderRadius: tokens.radius.pill,
    backgroundColor: tokens.color.porcelain,
    boxShadow: shadow('thumb', tokens.color.black),
  },
  core: {
    width: core,
    height: core,
    borderRadius: tokens.radius.pill,
    backgroundColor: tokens.color.emeraldDeep,
  },
});
