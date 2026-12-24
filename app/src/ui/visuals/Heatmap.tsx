import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { formatMoney } from '@/lib/format';
import type { Summary } from '@/lib/summary';

import { useEntrance } from '../motion/presets';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { heatCell, leadingBlanks } from './geometry';

export type HeatmapProps = {
  /** Every day of the month, 1 to its last, as `Summary.heat`. */
  heat: Summary['heat'];
  /** A day spending more than this (paise) is a heavy day, drawn red. */
  heavyAbove: number;
  /** The month shown, `YYYY-MM`: lines day 1 up under its weekday. Without it day 1 is Monday. */
  month?: string;
  /** Today's day of the month, outlined. */
  today?: number;
};

const WEEKDAYS = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];
const DAYS_IN_WEEK = 7;
/** Days start this small and pop to full size. */
const POP_FROM = 0.3;

/** What the heatmap shows, for screen readers. */
export function describeHeatmap(heat: Summary['heat'], heavyAbove: number): string {
  const orderDays = heat.filter(({ total }) => total > 0);
  if (orderDays.length === 0) return 'Order days: no orders this month yet.';
  const heaviest = orderDays.reduce((best, day) => (day.total > best.total ? day : best));
  const heavyDays = orderDays.filter(({ total }) => total > heavyAbove).length;
  return (
    `Order days: ${orderDays.length} days with orders, ${heavyDays} heavy. ` +
    `Heaviest day the ${ordinal(heaviest.day)}, ${formatMoney(heaviest.total)}.`
  );
}

function ordinal(day: number): string {
  const tens = day % 100;
  if (tens >= 11 && tens <= 13) return `${day}th`;
  const suffix = ['th', 'st', 'nd', 'rd'][day % 10] ?? 'th';
  return `${day}${suffix}`;
}

type Cell = { key: string; total: number | null; day: number | null };

/** The month as weeks of seven cells, blanks before the 1st and after the last day. */
function weeks(heat: Summary['heat'], month: string | undefined): Cell[][] {
  const blanks = month === undefined ? 0 : leadingBlanks(month);
  const cells: Cell[] = [
    ...Array.from({ length: blanks }, (_, index) => ({
      key: `lead-${index}`,
      total: null,
      day: null,
    })),
    ...heat.map(({ day, total }) => ({ key: `day-${day}`, total, day })),
  ];
  while (cells.length % DAYS_IN_WEEK !== 0) {
    cells.push({ key: `trail-${cells.length}`, total: null, day: null });
  }
  return Array.from({ length: cells.length / DAYS_IN_WEEK }, (_, week) =>
    cells.slice(week * DAYS_IN_WEEK, (week + 1) * DAYS_IN_WEEK),
  );
}

/**
 * The month as a calendar (approved Home mockup): one cell per day, emerald for a day with
 * orders, red for a heavy day, stronger the more was spent; today outlined. Days pop in one
 * after another.
 */
export function Heatmap({ heat, heavyAbove, month, today }: HeatmapProps) {
  const monthMax = Math.max(0, ...heat.map(({ total }) => total));
  return (
    <View
      testID="heatmap"
      accessible
      accessibilityRole="image"
      accessibilityLabel={describeHeatmap(heat, heavyAbove)}
      style={styles.grid}
    >
      <View style={styles.week}>
        {WEEKDAYS.map((weekday, index) => (
          <Text key={index} variant="caption" tone="muted" weight="semibold" style={styles.weekday}>
            {weekday}
          </Text>
        ))}
      </View>
      {weeks(heat, month).map((week) => (
        <View key={week[0]?.key} style={styles.week}>
          {week.map((cell) => (
            <Day
              key={cell.key}
              fill={cellFill(cell.total, heavyAbove, monthMax)}
              blank={cell.day === null}
              today={cell.day !== null && cell.day === today}
              order={cell.day ?? 0}
            />
          ))}
        </View>
      ))}
    </View>
  );
}

function cellFill(total: number | null, heavyAbove: number, monthMax: number): string {
  const cell = total === null ? null : heatCell(total, heavyAbove, monthMax);
  return cell === null ? tokens.color.graphite : alpha(tokens.color[cell.tone], cell.opacity);
}

function Day({
  fill,
  blank,
  today,
  order,
}: {
  fill: string;
  blank: boolean;
  today: boolean;
  order: number;
}) {
  const shown = useEntrance('fast', { delay: order * tokens.motion.stagger.heatDay });
  const pop = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ scale: POP_FROM + (1 - POP_FROM) * shown.value }],
  }));
  if (blank) return <View style={styles.cell} />;
  return (
    <Animated.View
      testID={`heat-day-${order}`}
      style={[styles.cell, { backgroundColor: fill }, today && styles.today, pop]}
    />
  );
}

const styles = StyleSheet.create({
  grid: { gap: tokens.space.xxs },
  week: { flexDirection: 'row', gap: tokens.space.xxs },
  weekday: { flex: 1, textAlign: 'center' },
  cell: { flex: 1, height: tokens.size.heatCell, borderRadius: tokens.radius.xs },
  today: { borderWidth: tokens.size.hairline * 1.5, borderColor: tokens.color.emerald },
});
