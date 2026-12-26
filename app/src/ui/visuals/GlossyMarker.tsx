import {
  Circle,
  Group,
  LinearGradient,
  RadialGradient,
  Rect,
  vec,
} from '@shopify/react-native-skia';
import { useDerivedValue, type SharedValue } from 'react-native-reanimated';

import { alpha, tokens } from '../tokens';
import type { Point } from './geometry';

const { chart } = tokens.size;
const { emerald } = tokens.color;
const colours = tokens.color.chart;

export type GlossyMarkerProps = {
  at: SharedValue<Point>;
  /** Where the stem under it ends (dp from the top). */
  base: number;
  opacity: SharedValue<number>;
  /** The visual's clock: the halo breathes by it. */
  seconds: SharedValue<number>;
};

/** The glossy ball that marks a place on a curve, in a breathing halo. Drawn in a Skia canvas. */
export function GlossyMarker({ at, base, opacity, seconds }: GlossyMarkerProps) {
  const move = useDerivedValue(() => [{ translateX: at.value.x }, { translateY: at.value.y }]);
  const halo = useDerivedValue(
    () => chart.halo + chart.haloSwing * Math.sin(seconds.value * tokens.motion.halo.pace),
  );
  const drop = useDerivedValue(() => Math.max(0, base - at.value.y));
  return (
    <Group transform={move} opacity={opacity}>
      <Rect x={-chart.stem / 2} y={0} width={chart.stem} height={drop}>
        <LinearGradient
          start={vec(0, 0)}
          end={vec(0, base)}
          colors={[alpha(emerald, 0.67), alpha(emerald, 0)]}
        />
      </Rect>
      <Circle cx={0} cy={0} r={halo}>
        <RadialGradient
          c={vec(0, 0)}
          r={chart.halo + chart.haloSwing}
          colors={[alpha(emerald, 0.53), alpha(emerald, 0)]}
        />
      </Circle>
      <Circle cx={0} cy={0} r={chart.dot}>
        <RadialGradient
          c={vec(-chart.dot / 3, -chart.dot * 0.4)}
          r={chart.dot * 1.4}
          colors={[tokens.color.white, colours.marker, colours.markerEdge]}
          positions={[0, 0.4, 1]}
        />
      </Circle>
    </Group>
  );
}
