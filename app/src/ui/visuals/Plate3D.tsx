import {
  BlurMask,
  Canvas,
  Circle,
  Group,
  RadialGradient,
  SweepGradient,
  vec,
} from '@shopify/react-native-skia';
import { useState } from 'react';
import { Image, StyleSheet, type ImageSourcePropType, type LayoutChangeEvent } from 'react-native';
import Animated, { useAnimatedStyle, useDerivedValue } from 'react-native-reanimated';

import { useLoop } from '../motion/presets';
import { useGyroTilt } from '../motion/useGyroTilt';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import { PlateRings } from './PlainPlate';

export type Plate3DProps = {
  /** The dish photo floating above the plate (a bundled `dishImage`). */
  image: ImageSourcePropType;
};

const scene = tokens.size.plateScene;
/** The plate is seen from 60° above, so it is half as tall as it is wide. */
const PLATE_SQUASH = 0.5;
/** Centres as shares of the scene's height (v3 Welcome). */
const PLATE_CENTRE = 0.54;
const DISH_CENTRE = 0.38;
/** How far (dp) the dish floats up and back. */
const BOB = 9;
const PERSPECTIVE = 900;
/** Glow opacity at rest and at the top of a breath. */
const GLOW = { rest: 0.28, peak: 0.46 };

/**
 * The Welcome scene (approved mockup): a dish photo floating over a plate whose sheen turns, a
 * soft emerald glow behind, the whole scene tilting with the phone. Reduce motion shows it still;
 * under 3 GiB of RAM the glow and the tilt are off.
 */
export function Plate3D({ image }: Plate3DProps) {
  const { lowRam } = useMotionPolicy();
  const [width, setWidth] = useState(0);
  const onLayout = (event: LayoutChangeEvent) => setWidth(event.nativeEvent.layout.width);

  const { tiltX, tiltY } = useGyroTilt();
  const spin = useLoop('plateSpin');
  const bob = useLoop('bob', { mirror: true });
  const breath = useLoop('breathe', { mirror: true, enabled: !lowRam });

  const plateY = scene.height * PLATE_CENTRE;
  const sheenTurn = useDerivedValue(() => [{ rotate: spin.value * 2 * Math.PI }]);
  const glowOpacity = useDerivedValue(() => GLOW.rest + (GLOW.peak - GLOW.rest) * breath.value);

  const tilt = useAnimatedStyle(() => ({
    transform: [
      { perspective: PERSPECTIVE },
      { rotateX: `${tiltX.value}deg` },
      { rotateY: `${tiltY.value}deg` },
    ],
  }));
  const float = useAnimatedStyle(() => ({ transform: [{ translateY: -BOB * bob.value }] }));

  const cx = width / 2;
  const plateR = scene.plate / 2;

  return (
    <Animated.View
      testID="plate-3d"
      style={[styles.scene, tilt]}
      onLayout={onLayout}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {width > 0 && (
        <Canvas style={StyleSheet.absoluteFill}>
          {!lowRam && (
            <Circle
              cx={cx}
              cy={plateY - plateR / 2}
              r={tokens.size.glow.size / 2}
              color={tokens.color.emeraldDeep}
              opacity={glowOpacity}
            >
              <BlurMask blur={tokens.size.glow.blur} style="normal" />
            </Circle>
          )}
          <Group origin={vec(cx, plateY)} transform={[{ scaleY: PLATE_SQUASH }]}>
            <PlateRings cx={cx} cy={plateY} r={plateR} />
            <Group origin={vec(cx, plateY)} transform={sheenTurn}>
              <Circle cx={cx} cy={plateY} r={plateR * 0.94}>
                <SweepGradient
                  c={vec(cx, plateY)}
                  colors={[
                    alpha(tokens.color.white, 0),
                    alpha(tokens.color.white, 0),
                    alpha(tokens.color.white, 0.09),
                    alpha(tokens.color.white, 0),
                  ]}
                  positions={[0, 0.7, 0.78, 0.86]}
                />
              </Circle>
            </Group>
          </Group>
        </Canvas>
      )}
      <Animated.View testID="plate-dish" style={[styles.dish, float]}>
        <Image source={image} style={styles.photo} resizeMode="cover" />
        <Canvas style={StyleSheet.absoluteFill}>
          <Circle cx={scene.dish / 2} cy={scene.dish / 2} r={scene.dish / 2}>
            <RadialGradient
              c={vec(scene.dish * 0.3, scene.dish * 0.22)}
              r={scene.dish * 0.45}
              colors={[alpha(tokens.color.white, 0.22), alpha(tokens.color.white, 0)]}
            />
          </Circle>
        </Canvas>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  scene: { height: scene.height, alignItems: 'center' },
  dish: {
    position: 'absolute',
    top: scene.height * DISH_CENTRE - scene.dish / 2,
    width: scene.dish,
    height: scene.dish,
    borderRadius: scene.dish / 2,
    borderWidth: scene.rim,
    borderColor: tokens.color.plate,
    overflow: 'hidden',
    boxShadow: `0 30px 44px ${alpha(tokens.color.black, 0.75)}`,
  },
  photo: { width: '100%', height: '100%' },
});
