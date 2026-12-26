import { DashPathEffect, Path } from '@shopify/react-native-skia';
import { useCallback, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { useDerivedValue } from 'react-native-reanimated';

import { DensityCanvas } from '../DensityCanvas';
import { useEntrance } from '../motion/presets';
import { useHorizontalPan } from '../motion/useHorizontalPan';
import { useVisualClock } from '../motion/useVisualClock';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { nearestIndex, runningGeometry } from './geometry';
import { GlossyMarker } from './GlossyMarker';
import { GlowCurve } from './GlowCurve';
import { boxOf } from './SpendChart';

export type RunChartProps = {
  /** What had been spent (paise) by the end of each day, as far as the month has come. */
  now: number[];
  /** The same of the month before, whole. */
  before: number[] | null;
  /** What the month is heading for at its end. */
  heading: number | null;
  /** The days in the month. */
  days: number;
  /** What it shows, for screen readers. */
  label: string;
  /** The day under the finger, as an index into `now`; null once it is let go. */
  onScrub: (day: number | null) => void;
};

const { chart } = tokens.size;
const DASH = [...chart.dash];

/** A month as it adds up day by day, over the month before it, with where it is heading. */
export function RunChart({ now, before, heading, days, label, onScrub }: RunChartProps) {
  const [{ width }, onLayout] = useLayoutSize();
  const { ref, seconds } = useVisualClock();
  const appeared = useEntrance('fast', { delay: tokens.motion.duration.draw });
  const [day, setDay] = useState<number | null>(null);
  // The same, for touches that arrive before the next render.
  const under = useRef<number | null>(null);
  const span = Math.max(days, before?.length ?? 0);
  const box = boxOf(width);
  const geometry = runningGeometry({ now, before, heading }, span, box);

  const select = useCallback(
    (next: number | null) => {
      if (next === under.current) return;
      under.current = next;
      setDay(next);
      onScrub(next);
    },
    [onScrub],
  );
  const last = now.length - 1;
  const touch = useCallback(
    (x: number) => select(Math.min(last, nearestIndex(x, span, boxOf(width)))),
    [select, last, span, width],
  );
  const letGo = useCallback(() => select(null), [select]);
  const handlers = useHorizontalPan({ onMove: touch, onTouch: touch, onEnd: letGo });

  const { x, y } = geometry.now.points[Math.min(day ?? last, last)] ?? { x: 0, y: 0 };
  const marker = useDerivedValue(() => ({ x, y }));
  return (
    <Animated.View
      ref={ref}
      testID="run-chart"
      accessible
      accessibilityRole="image"
      accessibilityLabel={label}
      style={styles.stage}
      onLayout={onLayout}
      {...handlers}
    >
      {width > 0 && (
        <View style={StyleSheet.absoluteFill} pointerEvents="none">
          <DensityCanvas style={StyleSheet.absoluteFill}>
            {geometry.before && geometry.before.line !== '' && (
              <Path
                path={geometry.before.line}
                style="stroke"
                strokeWidth={chart.stem}
                color={alpha(tokens.color.bone, 0.4)}
              />
            )}
            {geometry.ahead !== '' && (
              <Path
                path={geometry.ahead}
                style="stroke"
                strokeWidth={chart.stem}
                color={alpha(tokens.color.emerald, 0.7)}
              >
                <DashPathEffect intervals={DASH} />
              </Path>
            )}
            {geometry.now.line !== '' && (
              <GlowCurve line={geometry.now.line} area={geometry.now.area} box={box} />
            )}
            <GlossyMarker at={marker} base={box.base} opacity={appeared} seconds={seconds} />
          </DensityCanvas>
        </View>
      )}
    </Animated.View>
  );
}

const styles = StyleSheet.create({ stage: { height: chart.base } });
