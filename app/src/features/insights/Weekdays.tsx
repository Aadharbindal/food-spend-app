import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { formatCount, formatRupees } from '@/lib/format';
import { WEEKDAYS, weekdayTotals } from '@/lib/orderDays';
import { tick } from '@/ui/haptics';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

const { height, least } = tokens.size.weekdays;
const PICKED = [tokens.color.emeraldLight, tokens.color.emeraldDeep];
const OTHER = [tokens.color.grabber, tokens.color.skeletonHighlight];
/** Weeks start on Monday, as in the calendar on Home. */
const MONDAY_FIRST = [1, 2, 3, 4, 5, 6, 0];

export type WeekdaysProps = { orders: readonly { ordered_at: string; grand_total: number }[] };

/** On which weekdays the user orders, over all their orders; a tap says what one day costs. */
export function Weekdays({ orders }: WeekdaysProps) {
  const totals = weekdayTotals(orders);
  const most = Math.max(1, ...totals.map(({ times }) => times));
  const [tapped, setTapped] = useState<number | null>(null);
  const picked = tapped ?? totals.findIndex(({ times }) => times === most);
  const { times = 0, total = 0 } = totals[picked] ?? {};
  return (
    <View style={styles.section}>
      <View>
        <SectionTitle>The days you order on</SectionTitle>
        <Text tone="reading" tabular accessibilityLiveRegion="polite">
          {WEEKDAYS[picked]}s: {formatCount(times, 'order')}
          {times > 0 && `, ${formatRupees(total / times)} each on average`}
        </Text>
      </View>
      <View style={styles.days}>
        {MONDAY_FIRST.map((day) => {
          const count = totals[day]?.times ?? 0;
          const name = WEEKDAYS[day] ?? '';
          const lit = day === picked;
          return (
            <Pressable
              key={day}
              onPress={() => {
                tick();
                setTapped(day);
              }}
              accessibilityRole="button"
              accessibilityLabel={`${name}, ${formatCount(count, 'order')}`}
              accessibilityState={{ selected: lit }}
              style={(state) => [styles.day, dimmed(state)]}
            >
              <Text
                variant="caption"
                tone="muted"
                tabular
                maxFontSizeMultiplier={tokens.font.maxScale.cell}
              >
                {count}
              </Text>
              <View style={[styles.bar, { height: least + (count / most) * (height - least) }]}>
                <GradientFill colors={lit ? PICKED : OTHER} />
              </View>
              <Text
                variant="small"
                tone={lit ? 'bone' : 'muted'}
                weight="medium"
                maxFontSizeMultiplier={tokens.font.maxScale.cell}
              >
                {name.slice(0, 3)}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  days: { flexDirection: 'row', alignItems: 'flex-end', gap: tokens.space.xs },
  /** All as high as the highest, so that a day without orders is as easy to tap. */
  day: {
    flex: 1,
    alignSelf: 'stretch',
    alignItems: 'center',
    justifyContent: 'flex-end',
    gap: tokens.space.xxs,
  },
  bar: { alignSelf: 'stretch', borderRadius: tokens.radius.xs, overflow: 'hidden' },
});
