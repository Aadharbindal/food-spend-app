import { StyleSheet, View } from 'react-native';

import { formatCount } from '@/lib/format';
import { WEEKDAYS, weekdayCounts } from '@/lib/orderDays';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

const { height, least } = tokens.size.weekdays;
const MOST = [tokens.color.emeraldLight, tokens.color.emeraldDeep];
const OTHER = [tokens.color.grabber, tokens.color.skeletonHighlight];
/** Weeks start on Monday, as in the calendar on Home. */
const MONDAY_FIRST = [1, 2, 3, 4, 5, 6, 0];

/** On which weekdays the user orders, over all their orders. */
export function Weekdays({ orders }: { orders: readonly { ordered_at: string }[] }) {
  const counts = weekdayCounts(orders);
  const most = Math.max(1, ...counts);
  return (
    <View style={styles.section}>
      <SectionTitle>The days you order on</SectionTitle>
      <View style={styles.days}>
        {MONDAY_FIRST.map((day) => {
          const count = counts[day] ?? 0;
          const name = WEEKDAYS[day] ?? '';
          return (
            <View
              key={day}
              accessible
              accessibilityLabel={`${name}, ${formatCount(count, 'order')}`}
              style={styles.day}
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
                <GradientFill colors={count === most ? MOST : OTHER} />
              </View>
              <Text
                variant="small"
                tone={count === most ? 'bone' : 'muted'}
                weight="medium"
                maxFontSizeMultiplier={tokens.font.maxScale.cell}
              >
                {name.slice(0, 3)}
              </Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  days: { flexDirection: 'row', alignItems: 'flex-end', gap: tokens.space.xs },
  day: { flex: 1, alignItems: 'center', gap: tokens.space.xxs },
  bar: { alignSelf: 'stretch', borderRadius: tokens.radius.xs, overflow: 'hidden' },
});
