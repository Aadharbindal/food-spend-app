import { Canvas, Fill, ImageShader, Shader } from '@shopify/react-native-skia';
import { useEffect } from 'react';
import { StyleSheet, View, type ImageSourcePropType } from 'react-native';
import Animated, {
  useAnimatedReaction,
  useAnimatedStyle,
  useDerivedValue,
  useSharedValue,
  type SharedValue,
} from 'react-native-reanimated';

import { useHorizontalDrag } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { Photo } from '../primitives/Photo';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { unitRgba, waterEffect } from './shaders';
import { landing, photoPop, settle, TILE_REST, tileScene, type TileTurn } from './tileMotion';
import { useFramePlayer, type FrameSource } from './useFramePlayer';

export type SuccessTileProps = {
  /** Photos of the dishes just added; the first three are shown. */
  images: ImageSourcePropType[];
  /** Change it to play the landing again. */
  playKey: string | number;
};

const SOURCE: FrameSource = {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- how Metro bundles a file
  pack: require('../../../assets/visuals/tile.frames'),
  still: require('../../../assets/visuals/tile-still.webp'),
  stillFrame: 21,
  width: 560,
  height: 560,
};
const size = tokens.size.successTile;
const motion = tokens.motion.tile;
const PHOTOS = 3;
/** Under Reduce motion: long after the landing, on calm water. */
const STILL = { since: 9, clock: 2 };
const BACKGROUND = unitRgba(tokens.color.ink);

function DishPhoto({
  image,
  index,
  since,
}: {
  image: ImageSourcePropType;
  index: number;
  since: SharedValue<number>;
}) {
  const pop = useAnimatedStyle(() => {
    const { opacity, lift, tilt, scale } = photoPop(since.value, index);
    return {
      opacity,
      transform: [{ translateY: lift }, { rotate: `${tilt}deg` }, { scale }],
    };
  });
  return (
    <Animated.View testID={`success-photo-${index}`} style={[styles.photo, pop]}>
      <Photo source={image} />
    </Animated.View>
  );
}

/**
 * The upload-done reward (spec 5.2): a path-traced emerald tile drops onto rippling water, and
 * the added dishes pop in below. A drag spins the tile. Under 3 GiB of RAM the water has no
 * glints. The screen's own text says what was added.
 */
export function SuccessTile({ images, playKey }: SuccessTileProps) {
  const { reduced, lowRam } = useMotionPolicy();
  const [{ width }, onLayout] = useLayoutSize();
  const { ref, seconds, running } = useVisualClock(STILL.clock);
  const { handlers, dragged, held } = useHorizontalDrag();

  // The clock's reading when the landing on show began.
  const start = useSharedValue(0);
  const state = useSharedValue<TileTurn>({ turn: reduced ? TILE_REST : landing(0), speed: 0 });
  useEffect(() => {
    start.value = seconds.value;
  }, [playKey, start, seconds]);
  const since = useDerivedValue(() => (reduced ? STILL.since : seconds.value - start.value));

  useAnimatedReaction(
    () => ({ now: seconds.value, drag: dragged.value }),
    (current, previous) => {
      if (reduced) return;
      const frames = previous ? Math.max(0, current.now - previous.now) * 60 : 0;
      // The film turns the front to the left, so a drag to the right plays it back.
      const pulled = previous ? (previous.drag - current.drag) / motion.turnDrag : 0;
      if (since.value * 1000 < motion.spin) {
        state.value = { turn: landing(since.value), speed: 0 };
      } else if (held.value) {
        const speed = frames > 0 ? pulled / frames : state.value.speed;
        state.value = { turn: state.value.turn + pulled, speed };
      } else {
        state.value = settle(state.value, frames, current.now);
      }
    },
  );
  const position = useDerivedValue(() => state.value.turn);
  const { sheet, last, uniforms } = useFramePlayer(SOURCE, position, running);

  const water = useDerivedValue(() => ({
    ...uniforms.value,
    ...tileScene(since.value, seconds.value, width, !reduced),
    R: [width, size.height],
    bg: BACKGROUND,
    rich: lowRam ? 0 : 1,
  }));

  return (
    <View testID="success-tile">
      <Animated.View
        ref={ref}
        accessible
        accessibilityRole="image"
        accessibilityLabel="An emerald tile with a check mark floating over rippling water"
        style={styles.stage}
        onLayout={onLayout}
        {...handlers}
      >
        {width > 0 && (
          <Canvas style={StyleSheet.absoluteFill} pointerEvents="none">
            <Fill>
              <Shader source={waterEffect} uniforms={water}>
                <ImageShader image={sheet} />
                <ImageShader image={last} />
              </Shader>
            </Fill>
          </Canvas>
        )}
      </Animated.View>
      <View
        style={styles.photos}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {images.slice(0, PHOTOS).map((image, index) => (
          <DishPhoto key={index} image={image} index={index} since={since} />
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { height: size.height, backgroundColor: tokens.color.ink },
  photos: {
    flexDirection: 'row',
    justifyContent: 'center',
    gap: tokens.space.xs + tokens.space.xxs / 2,
    marginTop: -size.overlap,
  },
  photo: {
    width: size.photo,
    height: size.photo,
    borderRadius: tokens.radius.xl,
    borderWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.white, 0.12),
    backgroundColor: tokens.color.graphite,
    overflow: 'hidden',
  },
});
