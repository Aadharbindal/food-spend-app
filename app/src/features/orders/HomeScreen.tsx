import { useCallback, useMemo, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { usualMonth } from '@/lib/budget';
import { useNow } from '@/lib/foreground';
import { allMonths, monthOf, type Period } from '@/lib/summary';
import { alpha, tokens } from '@/ui/tokens';
import { useLayoutSize } from '@/ui/useLayoutSize';

import { BudgetForm } from './BudgetForm';
import { HomeSummary } from './HomeSummary';
import { HomeTop } from './HomeTop';
import { LatestOrders } from './LatestOrders';
import { MonthPicker } from './MonthPicker';
import { useDishItems, type OrderListRow } from './queries';
import { useBudget } from './useBudget';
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
  const [sheet, setSheet] = useState<'months' | 'budget' | null>(null);
  const closeSheet = useCallback(() => setSheet(null), []);
  const { budget, change: changeBudget } = useBudget();
  const usual = useMemo(() => usualMonth(orders, now), [orders, now]);
  const running = monthOf(asOf);
  const period = picked ?? running;
  const [notices, onNoticesLayout] = useLayoutSize();

  const pick = useCallback(
    (next: Period) => {
      setPicked(next === running ? null : next);
      closeSheet();
    },
    [running, closeSheet],
  );
  return (
    <TabScreen
      tab="home"
      sheet={
        sheet === 'months' ? (
          <MonthPicker all months={months} selected={period} onPick={pick} />
        ) : sheet === 'budget' && changeBudget ? (
          <BudgetForm
            budget={budget ?? null}
            usual={usual}
            onSave={changeBudget}
            onClose={closeSheet}
          />
        ) : null
      }
      onCloseSheet={closeSheet}
    >
      {/* The page starts below the status bar, and so does the spinner of a pull. */}
      <View style={[styles.screen, { paddingTop: insets.top }]}>
        <ScrollView
          testID="home-scroll"
          showsVerticalScrollIndicator={false}
          refreshControl={pull}
          contentContainerStyle={{ paddingBottom: room }}
        >
          {/* The light of the day further down reaches up behind these, and ends softly. */}
          <View style={styles.lightEnds} pointerEvents="none" />
          <View style={[styles.banner, notices.height > 0 && styles.bannerShown]}>
            <View testID="home-notices" onLayout={onNoticesLayout}>
              <OrdersNotices query={query} />
            </View>
          </View>
          <HomeTop now={asOf} period={scrubbed ?? period} onPickMonth={() => setSheet('months')} />
          <View style={styles.sections}>
            <HomeSummary
              orders={orders}
              dishItems={dishItems}
              now={now}
              period={period}
              scrubbed={scrubbed}
              onScrub={setScrubbed}
              onPick={pick}
              budget={budget}
              usual={usual}
              onBudget={changeBudget && (() => setSheet('budget'))}
            >
              <LatestOrders orders={orders} month={picked} />
            </HomeSummary>
          </View>
        </ScrollView>
      </View>
    </TabScreen>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  lightEnds: {
    zIndex: 1,
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    height: tokens.space.xxxl,
    backgroundImage: `linear-gradient(${tokens.color.ink}, ${alpha(tokens.color.ink, 0)})`,
  },
  banner: { zIndex: 1, paddingHorizontal: tokens.space.screen },
  /** Only with a notice in it: the greeting is at the very top otherwise. */
  bannerShown: { paddingVertical: tokens.space.xs },
  sections: { gap: tokens.space.xxl },
});
