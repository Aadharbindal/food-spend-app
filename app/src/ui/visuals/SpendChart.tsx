import { DashPathEffect, Path } from '@shopify/react-native-skia';
import { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View, type AccessibilityActionEvent, type TextStyle } from 'react-native';
import Animated, { useDerivedValue, useSharedValue, withTiming } from 'react-native-reanimated';

import { formatMoney, formatMonthShort, formatRupees } from '@/lib/format';
import type { Summary } from '@/lib/summary';

import { DensityCanvas } from '../DensityCanvas';
import { timing, useEntrance } from '../motion/presets';
import { useHorizontalPan } from '../motion/useHorizontalPan';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { GlossyMarker } from './GlossyMarker';
import { GlowCurve } from './GlowCurve';
import {
  curveY,
  nearestIndex,
  spendChartGeometry,
  type ChartBox,
  type ChartGeometry,
} from './geometry';

export type SpendChartProps = {
  /** Oldest first, as `Summary.months`. */
  months: Summary['months'];
  /** The monthly average (paise), drawn as a dashed line; null when there is none. */
  average: number | null;
  /** What the values are, for screen readers. */
  label?: string;
  /** The month under the finger, as an index into `months`; null once it is let go. */
  onScrub?: (monthIndex: number | null) => void;
};

const { chart } = tokens.size;
/** The dashed average line: dash and gap (dp). */
const DASH = [...chart.dash];

export function boxOf(width: number): ChartBox {
  const { height, padX, top, bottom, base } = chart;
  return { width, height, padX, top, bottom, base };
}

/** What the chart shows, for screen readers. */
export function describeSpendChart(
  months: Summary['months'],
  average: number | null,
  label = 'Spending by month',
): string {
  const parts = months.map(
    ({ month, total }) => `${formatMonthShort(month)} ${formatMoney(total)}`,
  );
  const averageText = average === null ? '' : ` Average ${formatRupees(average)}.`;
  return `${label}: ${parts.join(', ')}.${averageText}`;
}

/** Under its point, except the first and last of several: those keep to the screen margins. */
function monthPlace(index: number, points: ChartGeometry['points']): TextStyle {
  if (points.length > 1 && index === 0) return { left: tokens.space.screen, textAlign: 'left' };
  if (points.length > 1 && index === points.length - 1) {
    return { right: tokens.space.screen, textAlign: 'right' };
  }
  return { left: (points[index]?.x ?? 0) - chart.label / 2 };
}

/**
 * Values by month as a curve. Sliding a finger along it moves the glossy marker and
 * reports the month under it; letting go returns to the newest. Screen readers hear every
 * month and can step through them.
 */
export function SpendChart({ months, average, label, onScrub }: SpendChartProps) {
  const { reduced } = useMotionPolicy();
  const [{ width }, onLayout] = useLayoutSize();
  const { ref, seconds } = useVisualClock();
  const last = months.length - 1;
  const [scrubbed, setScrubbed] = useState<number | null>(null);
  // The same, for touches that arrive before the next render.
  const reported = useRef<number | null>(null);
  const selected = Math.min(scrubbed ?? last, last);

  const box = boxOf(width);
  const geometry = spendChartGeometry(
    months.map(({ total }) => total),
    average,
    box,
  );

  const select = useCallback(
    (index: number | null) => {
      if (index === reported.current) return;
      reported.current = index;
      setScrubbed(index);
      onScrub?.(index);
    },
    [onScrub],
  );
  const touch = useCallback(
    (x: number) => select(nearestIndex(x, months.length, boxOf(width))),
    [select, months.length, width],
  );
  const letGo = useCallback(() => select(null), [select]);
  const handlers = useHorizontalPan({ onMove: touch, onTouch: touch, onEnd: letGo });

  const step = ({ nativeEvent }: AccessibilityActionEvent) => {
    const by = nativeEvent.actionName === 'increment' ? 1 : -1;
    select(Math.max(0, Math.min(last, selected + by)));
  };

  // The marker slides along the curve to the selected month.
  const place = useSharedValue(selected);
  useEffect(() => {
    place.value = reduced ? selected : withTiming(selected, timing('base'));
  }, [selected, reduced, place]);
  const appeared = useEntrance('fast', { delay: tokens.motion.duration.draw });
  const { points, slopes } = geometry ?? { points: [], slopes: [] };
  const marker = useDerivedValue(() => {
    const first = points[0]?.x ?? 0;
    const end = points[points.length - 1]?.x ?? first;
    const x =
      points.length > 1 ? first + ((end - first) * place.value) / (points.length - 1) : first;
    return { x, y: curveY({ points, slopes }, place.value) };
  });
  const month = months[selected];
  return (
    <Animated.View
      ref={ref}
      testID="spend-chart"
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={describeSpendChart(months, average, label)}
      accessibilityValue={
        month && { text: `${formatMonthShort(month.month)}, ${formatMoney(month.total)}` }
      }
      accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
      onAccessibilityAction={step}
      style={{ height: box.height }}
      onLayout={onLayout}
      {...handlers}
    >
      {width > 0 && geometry && (
        <View style={StyleSheet.absoluteFill} pointerEvents="none">
          <DensityCanvas style={StyleSheet.absoluteFill}>
            {geometry.averageY !== null && (
              <Path
                path={`M${chart.padX} ${geometry.averageY} L${width - chart.padX} ${geometry.averageY}`}
                style="stroke"
                strokeWidth={tokens.size.hairline}
                color={alpha(tokens.color.bone, 0.25)}
              >
                <DashPathEffect intervals={DASH} />
              </Path>
            )}
            {geometry.line !== '' && <GlowCurve {...geometry} box={box} />}
            <GlossyMarker at={marker} base={box.base} opacity={appeared} seconds={seconds} />
          </DensityCanvas>
          {average !== null && (
            <Text
              variant="small"
              tone="muted"
              weight="medium"
              tabular
              maxFontSizeMultiplier={tokens.font.maxScale.tile}
              style={styles.average}
            >
              Average {formatRupees(average)}
            </Text>
          )}
          {months.map(({ month: key }, index) => (
            <Text
              key={key}
              testID={`chart-month-${index}`}
              variant="small"
              weight="medium"
              tone={index === selected ? 'bone' : 'muted'}
              numberOfLines={1}
              maxFontSizeMultiplier={tokens.font.maxScale.tile}
              style={[styles.month, monthPlace(index, points)]}
            >
              {formatMonthShort(key)}
            </Text>
          ))}
        </View>
      )}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  average: { position: 'absolute', left: tokens.space.screen, top: tokens.space.xs },
  month: { position: 'absolute', bottom: 0, width: chart.label, textAlign: 'center' },
});
