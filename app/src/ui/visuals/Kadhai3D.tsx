import { Canvas, Group, ImageShader, Rect, Shader } from '@shopify/react-native-skia';
import { StyleSheet } from 'react-native';
import Animated, {
  useAnimatedReaction,
  useDerivedValue,
  useSharedValue,
} from 'react-native-reanimated';

import { useHorizontalDrag } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { bowlEffect, steamEffect } from './shaders';
import { useFramePlayer, type FrameSource } from './useFramePlayer';

const SOURCE: FrameSource = {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- how Metro bundles a file
  pack: require('../../../assets/visuals/kadhai.frames'),
  still: require('../../../assets/visuals/kadhai-still.webp'),
  stillFrame: 0,
  width: 900,
  height: 750,
};
const { kadhai } = tokens.size;
const { turn, turnDrag } = tokens.motion.kadhai;
/** The moment (seconds) the steam is drawn at under Reduce motion. */
const STILL = 3;

/**
 * The Welcome scene (spec 5.2): a path-traced copper kadhai of chole that keeps turning, turns
 * by a sideways drag, and steams. Under 3 GiB of RAM there is no steam. In less space than its
 * height the whole scene is smaller, not cut off.
 */
export function Kadhai3D() {
  const { lowRam } = useMotionPolicy();
  const [{ width, height }, onLayout] = useLayoutSize();
  const { ref, seconds, running } = useVisualClock(STILL);
  const { handlers, dragged, held } = useHorizontalDrag();

  const position = useSharedValue(0);
  useAnimatedReaction(
    () => ({ now: seconds.value, drag: dragged.value }),
    (current, previous) => {
      if (!previous) return;
      const byItself = held.value ? 0 : ((current.now - previous.now) * 1000) / turn;
      // The film turns the front of the bowl to the left, so a drag to the right plays it back.
      position.value += byItself - (current.drag - previous.drag) / turnDrag;
    },
  );
  const { sheet, uniforms } = useFramePlayer(SOURCE, position, running);

  const across = width * kadhai.bowl;
  const box = {
    x: (width - across) / 2,
    y: kadhai.top,
    width: across,
    height: (across * SOURCE.height) / SOURCE.width,
  };
  const bowl = useDerivedValue(() => ({
    ...uniforms.value,
    box: [box.x, box.y, box.width, box.height],
  }));
  const steam = useDerivedValue(() => ({ R: [width, kadhai.steam], t: seconds.value }));

  return (
    <Animated.View
      ref={ref}
      testID="kadhai-3d"
      accessible
      accessibilityRole="image"
      accessibilityLabel="A hot copper kadhai of chole, turning slowly with steam rising"
      style={styles.stage}
      onLayout={onLayout}
      {...handlers}
    >
      {width > 0 && (
        <Canvas style={StyleSheet.absoluteFill} pointerEvents="none">
          <Group origin={{ x: width / 2, y: 0 }} transform={[{ scale: height / kadhai.height }]}>
            <Rect {...box}>
              <Shader source={bowlEffect} uniforms={bowl}>
                <ImageShader image={sheet} />
              </Shader>
            </Rect>
            {!lowRam && (
              <Rect x={0} y={0} width={width} height={kadhai.steam}>
                <Shader source={steamEffect} uniforms={steam} />
              </Rect>
            )}
          </Group>
        </Canvas>
      )}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  stage: { height: kadhai.height, flexShrink: 1, backgroundColor: tokens.color.ink },
});
