import { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { MonthPicker } from '@/features/orders/MonthPicker';
import { useFeeCharges, type OrderListRow } from '@/features/orders/queries';
import { usePullToRefresh } from '@/features/orders/usePullToRefresh';
import { OrdersNotices, WithOrders, type OrdersQuery } from '@/features/orders/WithOrders';
import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { useNow } from '@/lib/foreground';
import { orderPace } from '@/lib/habits';
import { allMonths, monthOf } from '@/lib/summary';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { FeesSection } from './FeesSection';
import { SavingsCard } from './SavingsCard';
import { Weekdays } from './Weekdays';

/** What the orders say about habits: what less would save, the fees, the weekdays. */
export function InsightsScreen() {
  return (
    <WithOrders tab="insights">
      {(orders, query) => <InsightsPage orders={orders} query={query} />}
    </WithOrders>
  );
}

function InsightsPage({ orders, query }: { orders: OrderListRow[]; query: OrdersQuery }) {
  const insets = useSafeAreaInsets();
  const room = useTabRoom();
  const charges = useFeeCharges();
  const pull = usePullToRefresh(() => Promise.all([query.refetch(), charges.refetch()]));
  const asOf = Math.max(useNow(), query.dataUpdatedAt);
  const now = useMemo(() => new Date(asOf), [asOf]);
  const pace = useMemo(() => orderPace(orders, now), [orders, now]);
  const months = useMemo(() => allMonths(orders, now), [orders, now]);
  const [picked, setPicked] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const month = picked ?? monthOf(asOf);
  return (
    <TabScreen
      tab="insights"
      sheet={
        picking ? (
          <MonthPicker
            months={months}
            selected={month}
            onPick={(next) => {
              setPicked(next);
              setPicking(false);
            }}
          />
        ) : null
      }
      onCloseSheet={() => setPicking(false)}
    >
      <View style={[styles.screen, { paddingTop: insets.top }]}>
        <ScrollView
          testID="insights-scroll"
          showsVerticalScrollIndicator={false}
          refreshControl={pull}
          contentContainerStyle={[styles.content, { paddingBottom: room }]}
        >
          <View style={styles.head}>
            <OrdersNotices query={query} />
            <Text variant="h1" weight="bold" accessibilityRole="header">
              Insights
            </Text>
          </View>
          <SavingsCard pace={pace} />
          <FeesSection orders={orders} month={month} onPickMonth={() => setPicking(true)} />
          <Weekdays orders={orders} />
        </ScrollView>
      </View>
    </TabScreen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  head: { gap: tokens.space.sm },
  content: {
    gap: tokens.space.xl,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.xs,
  },
});
