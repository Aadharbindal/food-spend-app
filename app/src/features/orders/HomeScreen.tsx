import { useCallback, useMemo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { useNow } from '@/lib/foreground';
import { allMonths, monthOf, type Period } from '@/lib/summary';
import { Glow } from '@/ui/primitives/Glow';
import { tokens } from '@/ui/tokens';
import { useLayoutSize } from '@/ui/useLayoutSize';

import { HomeSummary } from './HomeSummary';
import { HomeTop } from './HomeTop';
import { LatestOrders } from './LatestOrders';
import { MonthPicker } from './MonthPicker';
import { useDishItems, type OrderListRow } from './queries';
import { usePullToRefresh } from './usePullToRefresh';
import { OrdersNotices, WithOrders, type OrdersQuery } from './WithOrders';

/** Home (screen 4): a month's spending, and the newest orders. */
export function HomeScreen() {
  return (
    <WithOrders tab="home">
      {(orders, query) => <HomePage orders={orders} query={query} />}
    </WithOrders>
  );
}

function HomePage({ orders, query }: { orders: OrderListRow[]; query: OrdersQuery }) {
  const insets = useSafeAreaInsets();
  const room = useTabRoom();
  const dishItems = useDishItems();
  const pull = usePullToRefresh(() => Promise.all([query.refetch(), dishItems.refetch()]));
  // The clock, also offline. A pull past midnight moves it on too.
  const asOf = Math.max(useNow(), query.dataUpdatedAt);
  const now = useMemo(() => new Date(asOf), [asOf]);
  const months = useMemo(() => allMonths(orders, now), [orders, now]);
  /** Null follows the running month, also into the next one. */
  const [picked, setPicked] = useState<Period | null>(null);
  const [scrubbed, setScrubbed] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const running = monthOf(asOf);
  const period = picked ?? running;
  const [notices, onNoticesLayout] = useLayoutSize();

  const pick = useCallback(
    (next: Period) => {
      setPicked(next === running ? null : next);
      setPicking(false);
    },
    [running],
  );
  return (
    <TabScreen
      tab="home"
      sheet={picking ? <MonthPicker all months={months} selected={period} onPick={pick} /> : null}
      onCloseSheet={() => setPicking(false)}
    >
      {/* The page starts below the status bar, and so does the spinner of a pull. */}
      <View style={[styles.screen, { paddingTop: insets.top }]}>
        <Glow />
        <ScrollView
          testID="home-scroll"
          showsVerticalScrollIndicator={false}
          refreshControl={pull}
          contentContainerStyle={{ paddingBottom: room }}
        >
          <View style={[styles.banner, notices.height > 0 && styles.bannerShown]}>
            <View testID="home-notices" onLayout={onNoticesLayout}>
              <OrdersNotices query={query} />
            </View>
          </View>
          <HomeTop now={asOf} period={scrubbed ?? period} onPickMonth={() => setPicking(true)} />
          <View style={styles.sections}>
            <HomeSummary
              orders={orders}
              dishItems={dishItems}
              now={now}
              months={months}
              period={period}
              scrubbed={scrubbed}
              onScrub={setScrubbed}
              onPick={pick}
            />
            <LatestOrders orders={orders} month={picked} />
          </View>
        </ScrollView>
      </View>
    </TabScreen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  banner: { paddingHorizontal: tokens.space.screen },
  /** Only with a notice in it: the greeting is at the very top otherwise. */
  bannerShown: { paddingVertical: tokens.space.xs },
  sections: { gap: tokens.space.xxl },
});
