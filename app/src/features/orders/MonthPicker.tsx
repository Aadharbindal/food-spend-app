import { Pressable, StyleSheet, View } from 'react-native';

import { formatMoney, formatMonthLong, formatRupees, parseMonth } from '@/lib/format';
import { ALL_MONTHS, type Period, type Summary } from '@/lib/summary';
import { tick } from '@/ui/haptics';
import { Button } from '@/ui/primitives/Button';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { alpha, tokens } from '@/ui/tokens';

export type MonthPickerProps = {
  /** Every month with its total, the newest first (`allMonths`). */
  months: Summary['months'];
  selected: Period;
  onPick: (period: Period) => void;
  /** Whether all months together can be picked. */
  all?: boolean;
};

/** In a sheet: every month with what it cost, standing as high as it was dear. */
export function MonthPicker({ months, selected, onPick, all = false }: MonthPickerProps) {
  const most = Math.max(1, ...months.map(({ total }) => total));
  const years = [...new Set(months.map(({ month }) => parseMonth(month).year))];
  const pick = (period: Period) => {
    tick();
    onPick(period);
  };
  return (
    <View style={styles.picker}>
      <SectionTitle>Pick a month</SectionTitle>
      {all && (
        <Button kind="secondary" label="All months together" onPress={() => pick(ALL_MONTHS)} />
      )}
      {years.map((year) => (
        <View key={year} style={styles.year}>
          <Text variant="small" tone="muted" weight="semibold">
            {year}
          </Text>
          <View style={styles.months}>
            {months
              .filter(({ month }) => parseMonth(month).year === year)
              .map(({ month, total }) => (
                <Pressable
                  key={month}
                  onPress={() => pick(month)}
                  accessibilityRole="radio"
                  accessibilityLabel={`${formatMonthLong(month)} ${year}, ${formatMoney(total)}`}
                  accessibilityState={{ checked: month === selected }}
                  style={(state) => [
                    styles.month,
                    month === selected && styles.selected,
                    dimmed(state),
                  ]}
                >
                  {total > 0 && (
                    <View
                      style={[
                        styles.level,
                        { height: (total / most) * tokens.size.monthTile.height * FILL },
                      ]}
                    >
                      <GradientFill colors={LEVEL} />
                    </View>
                  )}
                  <Text
                    variant="small"
                    weight="medium"
                    numberOfLines={1}
                    maxFontSizeMultiplier={tokens.font.maxScale.cell}
                  >
                    {formatMonthLong(month)}
                  </Text>
                  <Text
                    variant="h3"
                    tabular
                    numberOfLines={1}
                    maxFontSizeMultiplier={tokens.font.maxScale.cell}
                  >
                    {formatRupees(total)}
                  </Text>
                </Pressable>
              ))}
          </View>
        </View>
      ))}
    </View>
  );
}

const { fill: FILL } = tokens.size.monthTile;
const LEVEL = [alpha(tokens.color.emeraldDeep, 0.42), alpha(tokens.color.emeraldDeep, 0.05)];

const styles = StyleSheet.create({
  picker: { gap: tokens.space.md },
  year: { gap: tokens.space.xs },
  months: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
  month: {
    // Three in a row, whatever the width of the phone.
    flexBasis: '30%',
    flexGrow: 1,
    maxWidth: '33%',
    height: tokens.size.monthTile.height,
    padding: tokens.space.sm,
    borderRadius: tokens.radius.lg,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.graphite,
    overflow: 'hidden',
  },
  selected: { borderColor: tokens.color.porcelain, borderWidth: tokens.size.hairline * 2 },
  level: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    borderTopWidth: tokens.size.hairline * 2,
    borderColor: tokens.color.emerald,
  },
});
