import { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { periodName } from '@/features/orders/homeText';
import { MonthPicker } from '@/features/orders/MonthPicker';
import { useDishItems, useFeeCharges, type OrderListRow } from '@/features/orders/queries';
import { usePullToRefresh } from '@/features/orders/usePullToRefresh';
import { OrdersNotices, WithOrders, type OrdersQuery } from '@/features/orders/WithOrders';
import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { knownCities } from '@/lib/cities';
import { useNow } from '@/lib/foreground';
import { parseInstant } from '@/lib/format';
import { orderPace } from '@/lib/habits';
import { allMonths, monthOf } from '@/lib/summary';
import { Pill } from '@/ui/primitives/Pill';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { DiscountsSection } from './DiscountsSection';
import { DishHabits } from './DishHabits';
import { FeeBands } from './FeeBands';
import { FeesSection } from './FeesSection';
import { Records } from './Records';
import { RunCard } from './RunCard';
import { SavingsCard } from './SavingsCard';
import { WeekRow } from './WeekRow';
import { Weekdays } from './Weekdays';
import { WhereItGoes } from './WhereItGoes';

/**
 * What the orders say: first about one month (how it goes, where the money went, the discounts, the fees), then
 * about habits (what less would save, the dishes, small orders, the weekdays, the records).
 */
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
  const dishItems = useDishItems();
  const pull = usePullToRefresh(() =>
    Promise.all([query.refetch(), charges.refetch(), dishItems.refetch()]),
  );
  const asOf = Math.max(useNow(), query.dataUpdatedAt);
  const now = useMemo(() => new Date(asOf), [asOf]);
  const pace = useMemo(() => orderPace(orders, now), [orders, now]);
  const months = useMemo(() => allMonths(orders, now), [orders, now]);
  const cities = useMemo(() => knownCities(orders).length > 0, [orders]);
  const [picked, setPicked] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const month = picked ?? monthOf(asOf);
  const theirs = useMemo(
    () => orders.filter(({ ordered_at }) => monthOf(parseInstant(ordered_at)) === month),
    [orders, month],
  );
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
            <View style={styles.title}>
              <Text variant="h1" weight="bold" accessibilityRole="header">
                Insights
              </Text>
              <Pill
                opens
                label={periodName(month)}
                hint="pick a month"
                onPress={() => setPicking(true)}
              />
            </View>
          </View>
          <RunCard orders={orders} now={now} month={month} />
          {theirs.length > 0 && (
            <>
              <WhereItGoes orders={theirs} month={month} cities={cities} dishItems={dishItems} />
              <DiscountsSection orders={theirs} month={month} />
              <FeesSection orders={theirs} />
            </>
          )}
          <Text variant="h1" weight="bold" accessibilityRole="header">
            Your habits
          </Text>
          <SavingsCard pace={pace} orders={orders} now={now} />
          <WeekRow />
          <DishHabits orders={orders} items={dishItems.data} now={now} />
          <FeeBands orders={orders} />
          <Weekdays orders={orders} />
          <Records orders={orders} now={now} />
        </ScrollView>
      </View>
    </TabScreen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  head: { gap: tokens.space.sm },
  title: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  content: {
    gap: tokens.space.xl,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.xs,
  },
});
