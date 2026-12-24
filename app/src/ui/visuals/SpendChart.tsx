import {
  Canvas,
  Circle,
  DashPathEffect,
  Group,
  LinearGradient,
  Path,
  vec,
} from '@shopify/react-native-skia';
import { useState } from 'react';
import { StyleSheet, View, type LayoutChangeEvent } from 'react-native';
import { useDerivedValue } from 'react-native-reanimated';

import { formatMoney, formatMonthShort } from '@/lib/format';
import type { Summary } from '@/lib/summary';

import { useEntrance, useLoop } from '../motion/presets';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { spendChartGeometry, type ChartBox } from './geometry';

export type SpendChartProps = {
  /** Oldest first, as `Summary.months`. */
  months: Summary['months'];
  /** The monthly average, drawn as a dashed line; null when there is none. */
  average: number | null;
};

const { chart } = tokens.size;
/** Room above the top value and below zero, so the dot and its pulse stay inside. */
const PAD = { top: chart.dot * 2, bottom: chart.dot };
/** The dashed average line: dash and gap (dp). */
const DASH = [3, 6];
/** The pulse ring grows to this many times the dot's radius as it fades. */
const PULSE_GROWTH = 1.5;

/** What the chart shows, for screen readers. */
export function describeSpendChart(months: Summary['months'], average: number | null): string {
  const parts = months.map(
    ({ month, total }) => `${formatMonthShort(month)} ${formatMoney(total)}`,
  );
  const averageText = average === null ? '' : ` Your average ${formatMoney(average)}.`;
  return `Spending by month: ${parts.join(', ')}.${averageText}`;
}

/**
 * The six-month spend line (approved Home mockup): it draws itself left to right, the area under
 * it fades in, the newest month pulses, and the dashed line is the user's average.
 */
export function SpendChart({ months, average }: SpendChartProps) {
  const [width, setWidth] = useState(0);
  const onLayout = (event: LayoutChangeEvent) => setWidth(event.nativeEvent.layout.width);

  const drawn = useEntrance('draw');
  const filled = useEntrance('count', { delay: tokens.motion.duration.slow });
  const pulse = useLoop('pulse', { mirror: true });
  const pulseRadius = useDerivedValue(() => chart.dot * (1 + (PULSE_GROWTH - 1) * pulse.value));
  const pulseOpacity = useDerivedValue(() => 0.45 * pulse.value);

  const box: ChartBox = { width, height: chart.height, padTop: PAD.top, padBottom: PAD.bottom };
  const geometry = spendChartGeometry(
    months.map(({ total }) => total),
    average,
    box,
  );
  const averageY = geometry.kind === 'empty' ? null : geometry.averageY;
  const last = months.length - 1;
  const dot =
    geometry.kind === 'path' ? geometry.last : geometry.kind === 'point' ? geometry.point : null;

  return (
    <View>
      <View
        testID="spend-chart"
        accessible
        accessibilityRole="image"
        accessibilityLabel={describeSpendChart(months, average)}
        style={styles.plot}
        onLayout={onLayout}
      >
        {width > 0 && (
          <Canvas style={StyleSheet.absoluteFill}>
            {geometry.kind === 'path' && (
              <Group>
                <Path path={geometry.area} opacity={filled}>
                  <LinearGradient
                    start={vec(0, 0)}
                    end={vec(0, chart.height)}
                    colors={[alpha(tokens.color.emerald, 0.42), alpha(tokens.color.emerald, 0)]}
                  />
                </Path>
                <Path
                  path={geometry.line}
                  style="stroke"
                  strokeWidth={chart.line}
                  strokeCap="round"
                  color={tokens.color.emerald}
                  end={drawn}
                />
              </Group>
            )}
            {averageY !== null && (
              <Path
                path={`M0 ${averageY} L${width} ${averageY}`}
                style="stroke"
                strokeWidth={chart.average}
                color={tokens.color.muted}
              >
                <DashPathEffect intervals={DASH} />
              </Path>
            )}
            {dot && (
              <Group>
                <Circle
                  cx={dot.x}
                  cy={dot.y}
                  r={pulseRadius}
                  opacity={pulseOpacity}
                  color={tokens.color.emerald}
                />
                <Circle cx={dot.x} cy={dot.y} r={chart.dot} color={tokens.color.emerald} />
              </Group>
            )}
          </Canvas>
        )}
        {averageY !== null && average !== null && (
          <View
            style={[styles.averageLabel, { top: averageY - tokens.size.caption.lineHeight / 2 }]}
          >
            <Text variant="caption" tone="muted" tabular>
              Your average {formatMoney(average)}
            </Text>
          </View>
        )}
      </View>
      <View style={styles.months} accessibilityElementsHidden importantForAccessibility="no">
        {months.map(({ month }, index) => (
          <Text
            key={month}
            variant="caption"
            tone={index === last ? 'bone' : 'muted'}
            weight={index === last ? 'semibold' : 'regular'}
          >
            {formatMonthShort(month)}
          </Text>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  plot: { height: chart.height },
  averageLabel: {
    position: 'absolute',
    left: 0,
    paddingRight: tokens.space.xs,
    borderRadius: tokens.radius.xs,
    backgroundColor: alpha(tokens.color.ink, 0.7),
  },
  months: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: tokens.space.xs,
  },
});
