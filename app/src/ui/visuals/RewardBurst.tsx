import { Check } from 'lucide-react-native';
import { useEffect } from 'react';
import { Image, StyleSheet, View, type ImageSourcePropType } from 'react-native';
import Animated, {
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  type SharedValue,
} from 'react-native-reanimated';

import { spring, useLoop } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { DIAGONAL, GradientFill } from '../primitives/GradientFill';
import { Icon } from '../primitives/Icon';
import { alpha, shadow, tokens } from '../tokens';

export type RewardBurstProps = {
  /** Up to four dish photos floating round the tile; more are ignored. */
  images: ImageSourcePropType[];
};

const burst = tokens.size.burst;
const RINGS = 3;
/** Ripple scale at the start and end of a ring's run (v3 `wave`). */
const RING_SCALE = { from: 0.45, to: 1.25 };
/** Under Reduce motion the rings rest at these points of their run, so the still shows depth. */
const STILL_RINGS = [0.2, 0.5, 0.8];
/** The tile's resting turn and where it lands from (degrees), and its starting scale. */
const TILE = { restDeg: -8, fromDeg: -30, fromScale: 0.2 };
/** How far (dp) and how much (degrees) a photo floats. */
const FLOAT = { lift: 10, turnDeg: 6 };
/** Where the photos sit round the stage (v3 Upload done), in dp from its edges. */
const PHOTO_SLOTS = [
  { left: -8, top: 22 },
  { right: -6, top: 50 },
  { left: 26, bottom: -8 },
  { right: 30, bottom: -4 },
] as const;

function Ring({ index }: { index: number }) {
  const wave = useLoop('ring', {
    delay: index * tokens.motion.stagger.ring,
    still: STILL_RINGS[index] ?? 0,
  });
  const ripple = useAnimatedStyle(() => ({
    opacity: 1 - wave.value,
    transform: [{ scale: RING_SCALE.from + (RING_SCALE.to - RING_SCALE.from) * wave.value }],
  }));
  return <Animated.View style={[styles.ring, ripple]} />;
}

function FloatingPhoto({ image, index }: { image: ImageSourcePropType; index: number }) {
  const drift = useLoop('float', { mirror: true, delay: index * tokens.motion.stagger.photo });
  const float = useAnimatedStyle(() => ({
    transform: [
      { translateY: -FLOAT.lift * drift.value },
      { rotate: `${FLOAT.turnDeg * drift.value}deg` },
    ],
  }));
  return (
    <Animated.View style={[styles.photo, PHOTO_SLOTS[index], float]}>
      <Image source={image} style={StyleSheet.absoluteFill} resizeMode="cover" />
    </Animated.View>
  );
}

/** The check tile lands with the bouncy spring; under Reduce motion it is already in place. */
function useLanding(): SharedValue<number> {
  const { reduced } = useMotionPolicy();
  const landed = useSharedValue(reduced ? 1 : 0);
  useEffect(() => {
    cancelAnimation(landed);
    landed.value = reduced ? 1 : withSpring(1, spring('bouncy'));
  }, [reduced, landed]);
  return landed;
}

/**
 * The upload-done reward (approved mockup): an emerald check tile lands, rings ripple out of it
 * and dish photos float round it. Decoration: the screen's text says what happened. Under 3 GiB
 * of RAM the tile has no glow.
 */
export function RewardBurst({ images }: RewardBurstProps) {
  const { lowRam } = useMotionPolicy();
  const landed = useLanding();
  const land = useAnimatedStyle(() => ({
    opacity: Math.min(1, landed.value),
    transform: [
      { rotate: `${TILE.fromDeg + (TILE.restDeg - TILE.fromDeg) * landed.value}deg` },
      { scale: TILE.fromScale + (1 - TILE.fromScale) * landed.value },
    ],
  }));
  return (
    <View
      testID="reward-burst"
      style={styles.stage}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {Array.from({ length: RINGS }, (_, index) => (
        <Ring key={index} index={index} />
      ))}
      {images.slice(0, PHOTO_SLOTS.length).map((image, index) => (
        <FloatingPhoto key={index} image={image} index={index} />
      ))}
      <Animated.View testID="reward-core" style={[styles.core, !lowRam && styles.glow, land]}>
        <GradientFill
          colors={[tokens.color.emeraldLight, tokens.color.emeraldShade]}
          direction={DIAGONAL}
          radius={tokens.radius.sheet}
        />
        <Icon icon={Check} size="hero" color="onEmerald" />
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  stage: {
    width: burst.stage,
    height: burst.stage,
    alignSelf: 'center',
    alignItems: 'center',
    justifyContent: 'center',
  },
  ring: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    borderRadius: burst.stage / 2,
    borderWidth: burst.ring,
    borderColor: alpha(tokens.color.emerald, 0.5),
  },
  photo: {
    position: 'absolute',
    width: burst.photo,
    height: burst.photo,
    borderRadius: tokens.radius.sm,
    overflow: 'hidden',
    backgroundColor: tokens.color.graphite,
  },
  core: {
    width: burst.core,
    height: burst.core,
    borderRadius: tokens.radius.sheet,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  /** The tile's emerald glow (v3 `.core`), off under 3 GiB of RAM. */
  glow: { boxShadow: shadow('burst', tokens.color.emerald) },
});
