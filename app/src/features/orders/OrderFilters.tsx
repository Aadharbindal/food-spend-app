import { ScrollView, StyleSheet } from 'react-native';

import type { OrderSort } from '@/lib/orderSearch';
import { ALL_MONTHS, type Period } from '@/lib/summary';
import { Pill } from '@/ui/primitives/Pill';
import { tokens } from '@/ui/tokens';

import { periodName } from './homeText';

export const SORTS: Record<OrderSort, string> = {
  newest: 'Newest first',
  oldest: 'Oldest first',
  costliest: 'Most expensive',
};

export type OrderFiltersProps = {
  period: Period;
  sort: string;
  large: boolean;
  onMonth: () => void;
  onSort: () => void;
  onLarge: () => void;
};

/** Which orders, and in which order; the row runs off the edge of the screen. */
export function OrderFilters({ period, sort, large, onMonth, onSort, onLarge }: OrderFiltersProps) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      keyboardShouldPersistTaps="handled"
      style={styles.scroll}
      contentContainerStyle={styles.row}
    >
      <Pill
        opens
        label={periodName(period)}
        hint="pick a month"
        selected={period !== ALL_MONTHS}
        onPress={onMonth}
      />
      <Pill opens label={sort} hint="change the order" onPress={onSort} />
      <Pill label="Over ₹500" selected={large} onPress={onLarge} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { marginHorizontal: -tokens.space.screen },
  row: {
    gap: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
    // Room for the touch areas, which reach past the pills.
    paddingVertical: tokens.space.xxs,
  },
});
