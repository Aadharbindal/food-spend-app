import { StyleSheet, View } from 'react-native';

import { useOrders } from '@/features/orders/queries';
import { useBudget } from '@/features/orders/useBudget';
import { budgetCrossed, budgetToday } from '@/lib/budget';
import { useNow } from '@/lib/foreground';
import {
  formatCount,
  formatMoney,
  formatMonthLong,
  formatPercent,
  formatRupees,
  parseInstant,
} from '@/lib/format';
import { monthOf } from '@/lib/summary';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

/**
 * Says so when the orders just added took the running month past 80% of its budget, or past all
 * of it. Only the orders that take it there do, so it comes once.
 * @param added the IDs of the new orders
 */
export function BudgetWarning({ added }: { added: readonly string[] }) {
  const orders = useOrders().data;
  const { budget } = useBudget();
  const now = new Date(useNow());
  if (orders === undefined || budget == null) return null;
  const month = monthOf(now.getTime());
  const fresh = new Set(added);
  const addedNow = orders
    .filter(({ id, ordered_at }) => fresh.has(id) && monthOf(parseInstant(ordered_at)) === month)
    .reduce((sum, { grand_total }) => sum + grand_total, 0);
  const { spent, share, left, daysToGo } = budgetToday(orders, now, budget);
  const crossed = budgetCrossed(spent - addedNow, spent, budget);
  if (crossed === null) return null;
  const name = formatMonthLong(month);
  return (
    <GlassCard tone="fee" style={styles.card}>
      <View accessible style={styles.words}>
        <Text variant="h3">
          {crossed === 'nearly'
            ? `${formatPercent(share)} of ${name}’s budget is used`
            : `${name}’s budget is used up`}
        </Text>
        <View style={styles.track}>
          <View style={[styles.used, { width: `${Math.min(1, share) * 100}%` }]} />
        </View>
        <View style={styles.ends}>
          <Text variant="small" weight="semibold" tabular>
            {formatMoney(spent)} of {formatRupees(budget)}
          </Text>
          <Text variant="small" weight="semibold" tone={left < 0 ? 'red' : 'bone'} tabular>
            {formatMoney(Math.abs(left))} {left < 0 ? 'over' : 'left'}
          </Text>
        </View>
        <Text variant="small" tone="reading">
          {daysToGo === 0 ? 'Today is its last day.' : `${formatCount(daysToGo, 'day')} to go.`}
        </Text>
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  card: { padding: tokens.space.md },
  words: { gap: tokens.space.xs },
  track: {
    height: tokens.size.slider.track,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
    backgroundColor: tokens.color.skeletonHighlight,
  },
  used: { height: '100%', backgroundColor: tokens.color.red },
  ends: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
});
