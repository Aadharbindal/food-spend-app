import {
  Circle,
  ColorMatrix,
  Group,
  Image,
  Mask,
  Path,
  Shadow,
  SweepGradient,
  useImage,
  vec,
  type SkImage,
} from '@shopify/react-native-skia';
import { useEffect, type ReactNode } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSharedValue, withTiming } from 'react-native-reanimated';

import { DensityCanvas } from '../DensityCanvas';
import { useCovered } from '../motion/curtain';
import { timing } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import type { Daylight } from './daylight';

export type BudgetPlateProps = {
  /** How far round the rim lights up, 0 to 1. */
  share: number;
  /** The budget is used up: the light is red. */
  over: boolean;
  /** The light behind it, which its edge catches. */
  light?: Pick<Daylight, 'angle' | 'near'>;
  /** What lies on the plate. */
  children: ReactNode;
};

const RESTING = require('../../../assets/visuals/budget.webp');
const LIT = require('../../../assets/visuals/budget-on.webp');
const SPOON = require('../../../assets/visuals/spoon.webp');
const FORK = require('../../../assets/visuals/fork.webp');
const { most, band, cutlery } = tokens.size.budgetPlate;

/** Turns the emerald of the lit rim into our red; greys stay as they are. */
const RED = [0, 1, 0, 0, 0, 0.85, 0.05, 0.1, 0, 0, 0.8, 0.05, 0.15, 0, 0, 0, 0, 0, 1, 0];

/**
 * A plate from above whose rim lights up as the month's money goes, from the top round. A spoon lies
 * on it over the words, and a fork under them.
 */
export function BudgetPlate({ share, over, light, children }: BudgetPlateProps) {
  const [{ width: size }, onLayout] = useLayoutSize();
  const resting = useImage(RESTING);
  const lit = useImage(LIT);
  const spoon = useImage(SPOON);
  const fork = useImage(FORK);
  const larger = Math.min(useWindowDimensions().fontScale, tokens.font.maxScale.tile) - 1;
  const { reduced } = useMotionPolicy();
  const covered = useCovered();
  const end = Math.min(1, Math.max(0, share));
  const shown = useSharedValue(reduced ? end : 0);
  useEffect(() => {
    if (reduced) shown.value = end;
    else if (!covered) shown.value = withTiming(end, timing('draw'));
  }, [end, reduced, covered, shown]);

  const box = { x: 0, y: 0, width: size, height: size };
  const thick = (size / 2) * band;
  // Large words take more room between the two.
  const off = size * (cutlery.off + Math.max(0, larger) * cutlery.further);
  return (
    <View style={styles.widest}>
      <View testID="budget-plate" onLayout={onLayout} style={styles.plate}>
        {size > 0 && resting && lit && (
          <DensityCanvas style={StyleSheet.absoluteFill} pointerEvents="none">
            <Image image={resting} {...box} />
            <Mask
              mask={
                <Path
                  path={roundFromTop(size / 2, (size - thick) / 2)}
                  style="stroke"
                  strokeWidth={thick}
                  end={shown}
                />
              }
            >
              <Image image={lit} {...box}>
                {over && <ColorMatrix matrix={RED} />}
              </Image>
            </Mask>
            {light && <Rim plate={size} {...light} />}
            <Lying image={spoon} plate={size} middle={size / 2 - off} />
            <Lying image={fork} plate={size} middle={size / 2 + off} />
          </DensityCanvas>
        )}
        {children}
      </View>
    </View>
  );
}

/** The light from behind on the plate's edge, and fainter on the edge inside it. */
function Rim({ plate, angle, near }: { plate: number } & Pick<Daylight, 'angle' | 'near'>) {
  const middle = plate / 2;
  // The gradient begins at the right, so all of it is turned to where the light is.
  const turn = [{ rotate: ((angle - 90 - RIM.wide / 2) * Math.PI) / 180 }];
  return (
    <Group origin={vec(middle, middle)} transform={turn}>
      <SweepGradient
        c={vec(middle, middle)}
        start={0}
        end={RIM.wide}
        colors={[alpha(near, 0), near, alpha(near, 0)]}
      />
      {RIM.edges.map(({ at, opacity }) => (
        <Circle
          key={at}
          cx={middle}
          cy={middle}
          r={middle * at}
          style="stroke"
          strokeWidth={RIM.line}
          opacity={opacity}
        />
      ))}
    </Group>
  );
}

/** Where the two edges are (shares of the radius), their line, and how far round they shine. */
const RIM = {
  wide: 120,
  line: 1.6,
  edges: [
    { at: 0.984, opacity: 1 },
    { at: 0.94, opacity: 0.45 },
  ],
};

type LyingProps = {
  image: SkImage | null;
  /** The plate's width, and how far down it the middle of this is. */
  plate: number;
  middle: number;
};

/** A spoon or a fork across the plate, with the shadow it throws on it. */
function Lying({ image, plate, middle }: LyingProps) {
  if (image === null) return null;
  const width = plate * cutlery.long;
  const height = (width * image.height()) / image.width();
  const { y, blur } = cutlery.shadow;
  return (
    <Image
      image={image}
      x={(plate - width) / 2}
      y={middle - height / 2}
      width={width}
      height={height}
    >
      <Shadow dx={0} dy={y} blur={blur} color={alpha(tokens.color.black, 0.8)} />
    </Image>
  );
}

/** A circle that begins and ends at the top, clockwise. */
const roundFromTop = (centre: number, radius: number): string => {
  const [top, bottom] = [centre - radius, centre + radius];
  return `M${centre} ${top}A${radius} ${radius} 0 0 1 ${centre} ${bottom}A${radius} ${radius} 0 0 1 ${centre} ${top}`;
};

const styles = StyleSheet.create({
  // Apart from the plate: a square takes its height from its width before a limit cuts that.
  widest: { width: '100%', maxWidth: most, alignSelf: 'center' },
  plate: {
    aspectRatio: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
