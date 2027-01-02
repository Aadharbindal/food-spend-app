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
} from '@/lib/format';
import { monthOf, type OrderRow } from '@/lib/summary';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

export type Warning = {
  crossed: 'nearly' | 'usedUp';
  month: string;
  budget: number;
} & Pick<ReturnType<typeof budgetToday>, 'spent' | 'share' | 'left' | 'daysToGo'>;

/**
 * What to warn of when the orders just added took the running month past 80% of its budget, or
 * past all of it. Only the orders that take it there do, so it comes once. Null: nothing.
 * @param added the new orders; the list of orders may not have them yet
 */
export function useBudgetWarning(added: readonly OrderRow[]): Warning | null {
  const orders = useOrders().data;
  const { budget } = useBudget();
  const now = new Date(useNow());
  if (orders === undefined || budget == null) return null;
  const fresh = new Set(added.map(({ id }) => id));
  const before = orders.filter(({ id }) => !fresh.has(id));
  const { spent, share, left, daysToGo } = budgetToday([...before, ...added], now, budget);
  const crossed = budgetCrossed(budgetToday(before, now, budget).spent, spent, budget);
  if (crossed === null) return null;
  return { crossed, month: monthOf(now.getTime()), budget, spent, share, left, daysToGo };
}

export function BudgetWarning(warning: Warning) {
  const { crossed, month, budget, spent, share, left, daysToGo } = warning;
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
