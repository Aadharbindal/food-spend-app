import { Rect, Shader } from '@shopify/react-native-skia';
import { useEffect, useMemo, type ReactNode } from 'react';
import { Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import Animated, {
  useAnimatedStyle,
  useDerivedValue,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';

import { DensityCanvas } from '../DensityCanvas';
import { tick } from '../haptics';
import { timing } from '../motion/presets';
import { useGyroTilt } from '../motion/useGyroTilt';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { shadow, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { steelEffect, unitRgba } from './shaders';

const { corner, depth, height: least, larger } = tokens.size.card;
const { sway, by, lean } = tokens.motion.card;
const { maxTiltDeg } = tokens.motion.parallax;
/** The moment on the clock at which the light stands well: for a card that does not move. */
const STILL = sway * 0.6;
const INK = unitRgba(tokens.color.ink).slice(0, 3);

export type SteelCardProps = {
  front: ReactNode;
  back: ReactNode;
  turned: boolean;
  onTurn: () => void;
  /** What the side that shows says. */
  label: string;
};

/**
 * A card of black steel. The light on it moves with the phone, and a tap turns it over. It is one
 * drawing: half way round, when it stands on its edge, the other side's words take over.
 */
export function SteelCard({ front, back, turned, onTurn, label }: SteelCardProps) {
  const [{ width }, onLayout] = useLayoutSize();
  const { reduced } = useMotionPolicy();
  const { ref, seconds, running } = useVisualClock(STILL);
  const tilt = useGyroTilt(running);
  const scale = Math.min(useWindowDimensions().fontScale, tokens.font.maxScale.tile);
  const height = least + Math.max(0, scale - 1) * larger;

  /** Degrees it is turned: 0 is the front, 180 the back. */
  const angle = useSharedValue(turned ? 180 : 0);
  useEffect(() => {
    const to = turned ? 180 : 0;
    angle.set(reduced ? to : withTiming(to, timing('slow', 'overshoot')));
  }, [turned, reduced, angle]);

  const light = useDerivedValue(() => {
    const round = (seconds.value / sway) * 2 * Math.PI;
    const turning = Math.sin((angle.value * Math.PI) / 180);
    const side = -by[0] * Math.cos(round) + tilt.value / maxTiltDeg + turning;
    return [Math.max(-1, Math.min(1, side)), by[1] * Math.cos(round)];
  });
  const still = useMemo(() => ({ R: [width, height], corner, ink: INK }), [width, height]);
  const uniforms = useDerivedValue(() => ({
    ...still,
    tilt: light.value,
    back: angle.value > 90 ? 1 : 0,
  }));
  const standing = useAnimatedStyle(() => {
    const shown = angle.value > 90 ? angle.value - 180 : angle.value;
    const [side = 0, up = 0] = light.value;
    return {
      transform: [
        { perspective: depth },
        { rotateX: `${up * -lean}deg` },
        { rotateY: `${shown + side * lean}deg` },
      ],
    };
  });
  const onFront = useAnimatedStyle(() => ({ opacity: angle.value > 90 ? 0 : 1 }));
  const onBack = useAnimatedStyle(() => ({ opacity: angle.value > 90 ? 1 : 0 }));
  return (
    <Pressable
      testID="steel-card"
      onLayout={onLayout}
      onPress={() => {
        tick();
        onTurn();
      }}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint="Turns the card over"
      accessibilityLiveRegion="polite"
      style={{ height }}
    >
      <Animated.View ref={ref} style={[styles.card, standing]} pointerEvents="none">
        {width > 0 && (
          <DensityCanvas style={StyleSheet.absoluteFill}>
            <Rect x={0} y={0} width={width} height={height}>
              <Shader source={steelEffect} uniforms={uniforms} />
            </Rect>
          </DensityCanvas>
        )}
        <Animated.View style={[styles.side, onFront]}>{front}</Animated.View>
        <Animated.View style={[styles.side, onBack]}>{back}</Animated.View>
      </Animated.View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: { flex: 1, borderRadius: corner, boxShadow: shadow('menu', tokens.color.black) },
  side: { ...StyleSheet.absoluteFill, padding: tokens.space.lg },
});
