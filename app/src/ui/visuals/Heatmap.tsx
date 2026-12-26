import { StyleSheet, View, type ViewStyle } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { formatMoney } from '@/lib/format';
import type { Summary } from '@/lib/summary';

import { useEntrance } from '../motion/presets';
import { Text, type TextTone } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { heatCell, leadingBlanks, type HeatLevel } from './geometry';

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
/** Between days, both ways: room for today's outline and the shadows. */
const GAP = tokens.space.xs;
/** Days start small and pop to full size. */
const POP_FROM = tokens.motion.from.day;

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
 * The month as a calendar (approved Home sample): one key per day, flat without orders, standing
 * higher and brighter the more was spent, red for a heavy day; today outlined. Days pop up one
 * after another.
 */
export function Heatmap({ heat, heavyAbove, month, today }: HeatmapProps) {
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
          {week.map(({ key, day, total }) =>
            day === null ? (
              <View key={key} style={styles.blank} />
            ) : (
              <Day
                key={key}
                day={day}
                level={heatCell(total ?? 0, heavyAbove)}
                today={day === today}
              />
            ),
          )}
        </View>
      ))}
    </View>
  );
}

function Day({ day, level, today }: { day: number; level: HeatLevel; today: boolean }) {
  const shown = useEntrance('fast', { delay: day * tokens.motion.stagger.heatDay });
  const { lift, rise: share } = tokens.size.heatCell;
  const rise = lift[level] * share;
  const pop = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [
      { translateY: -rise * shown.value },
      { scale: POP_FROM + (1 - POP_FROM) * shown.value },
    ],
  }));
  return (
    <Animated.View
      testID={`heat-day-${day}`}
      style={[styles.cell, CELL[level], today && styles.today, pop]}
    >
      <Text
        variant="small"
        weight="semibold"
        tone={DAY_TONE[level]}
        tabular
        maxFontSizeMultiplier={tokens.font.maxScale.cell}
      >
        {day}
      </Text>
    </Animated.View>
  );
}

const { black, white, heat, emerald, red } = tokens.color;

/** A raised key: lit from above, darker towards its foot, with a shadow as deep as it is high. */
function raised(backgroundColor: string, level: HeatLevel): ViewStyle {
  const lift = tokens.size.heatCell.lift[level];
  const light = `${alpha(white, 0.32)}, ${alpha(white, 0)} 45%, ${alpha(black, 0)} 45%, ${alpha(black, 0.34)}`;
  return {
    backgroundColor,
    experimental_backgroundImage: `linear-gradient(160deg, ${light})`,
    boxShadow: [
      `inset 0 1px 0 ${alpha(white, 0.55)}`,
      `inset 0 -3px 5px ${alpha(black, 0.25)}`,
      `0 ${lift}px ${lift * 2}px ${alpha(black, 0.73)}`,
    ].join(', '),
  };
}

const CELL: Record<HeatLevel, ViewStyle> = {
  0: { backgroundColor: heat.empty, boxShadow: `inset 0 2px 4px ${alpha(black, 0.55)}` },
  1: raised(heat.low, 1),
  2: raised(heat.middle, 2),
  3: raised(emerald, 3),
  4: raised(red, 4),
};
const DAY_TONE: Record<HeatLevel, TextTone> = {
  0: 'muted',
  1: 'bone',
  2: 'onEmerald',
  3: 'onEmerald',
  4: 'onEmerald',
};

const styles = StyleSheet.create({
  grid: { gap: GAP },
  week: { flexDirection: 'row', gap: GAP },
  weekday: { flex: 1, textAlign: 'center' },
  blank: { flex: 1 },
  cell: {
    flex: 1,
    height: tokens.size.heatCell.height,
    borderRadius: tokens.radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
  today: {
    outlineWidth: tokens.size.hairline * 2,
    outlineOffset: tokens.size.hairline * 2,
    outlineColor: tokens.color.bone,
  },
});
