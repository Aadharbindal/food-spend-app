import { Fill, Group, ImageShader, Shader } from '@shopify/react-native-skia';
import { useEffect, useRef } from 'react';
import { StyleSheet, View, type ImageSourcePropType } from 'react-native';
import Animated, {
  useAnimatedReaction,
  useAnimatedStyle,
  useDerivedValue,
  useSharedValue,
  type SharedValue,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { DensityCanvas } from '../DensityCanvas';
import { useHorizontalDrag } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { Photo } from '../primitives/Photo';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { preloadFrames } from './framePreload';
import { unitRgba, waterEffect } from './shaders';
import { StageEnd } from './StageEnd';
import {
  landing,
  moveTile,
  photoPop,
  SHONE,
  TILE_REST,
  tileScene,
  type TileState,
} from './tileMotion';
import { useFramePlayer, type FrameSource } from './useFramePlayer';

export type SuccessTileProps = {
  /** Photos of the dishes just added; the first three are shown. */
  images: ImageSourcePropType[];
  /** Change it to play the landing again. */
  playKey: string | number;
  /**
   * The stage's height (dp), for a short screen: first the water gives way, then, under
   * `successTile.least`, the tile and its water get smaller. The photos keep their size.
   */
  height?: number;
  /** The landing's shine has crossed the tile. Never called under Reduce motion. */
  onShone?: () => void;
};

const SOURCE: FrameSource = {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- how Metro bundles a file
  pack: require('../../../assets/visuals/tile.frames'),
  still: require('../../../assets/visuals/tile-still.webp'),
  stillFrame: 21,
  width: 560,
  height: 560,
};
/** Reads the tile's frames while the user is still on the step before it. */
export const preloadSuccessTile = () => preloadFrames(SOURCE.pack);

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
export function SuccessTile({ images, playKey, height = size.height, onShone }: SuccessTileProps) {
  const { reduced, lowRam } = useMotionPolicy();
  const [{ width }, onLayout] = useLayoutSize();
  const { ref, seconds, running } = useVisualClock(STILL.clock);
  const { handlers, dragged, held } = useHorizontalDrag();

  // The clock's reading when the landing on show began; null while it waits for its frames.
  const start = useSharedValue<number | null>(null);
  const spins = useSharedValue(true);
  const since = useDerivedValue(() => {
    if (reduced) return STILL.since;
    return start.value === null ? 0 : seconds.value - start.value;
  });
  const state = useSharedValue<TileState>({
    turn: reduced ? TILE_REST : landing(0),
    speed: 0,
    now: 0,
    drag: 0,
    pulled: 0,
  });
  useAnimatedReaction(
    () => ({
      now: seconds.value,
      drag: dragged.value,
      held: held.value,
      since: since.value,
      spins: spins.value,
    }),
    (input) => {
      if (!reduced) state.value = moveTile(state.value, input);
    },
  );
  // By the clock of the drawing: a timer would cut the shine short on a phone that is busy.
  useAnimatedReaction(
    () => !reduced && since.value >= SHONE,
    (shone, before) => {
      if (shone && before === false && onShone) scheduleOnRN(onShone);
    },
  );
  const position = useDerivedValue(() => state.value.turn);
  const { sheet, last, uniforms, pack } = useFramePlayer(SOURCE, position, running);

  /** The `playKey` whose landing has begun. */
  const begun = useRef<string | number | null>(null);
  useEffect(() => {
    if (!running || begun.current === playKey) return;
    const begin = () => {
      begun.current = playKey;
      spins.set(pack === 'ready');
      start.set(seconds.get());
    };
    if (pack !== 'loading') {
      begin();
      return;
    }
    // A tile that falls first and starts to spin halfway would jump: it waits for its frames,
    // but not for long.
    start.set(null);
    const timer = setTimeout(begin, motion.patience);
    return () => clearTimeout(timer);
  }, [running, playKey, pack, spins, start, seconds]);

  const scale = Math.min(1, height / size.least);
  const place = [{ translateX: (width * (1 - scale)) / 2 }, { scale }];
  const water = useDerivedValue(() => ({
    ...uniforms.value,
    ...tileScene(since.value, seconds.value, width, !reduced),
    R: [width, height / scale],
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
        testID="success-stage"
        style={[styles.stage, { height }]}
        onLayout={onLayout}
        {...handlers}
      >
        {width > 0 && (
          <DensityCanvas style={StyleSheet.absoluteFill} pointerEvents="none">
            <Group transform={place}>
              <Fill>
                <Shader source={waterEffect} uniforms={water}>
                  <ImageShader image={sheet} />
                  <ImageShader image={last} />
                </Shader>
              </Fill>
            </Group>
            <StageEnd width={width} height={height} scale={scale} />
          </DensityCanvas>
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
  stage: { backgroundColor: tokens.color.ink },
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
