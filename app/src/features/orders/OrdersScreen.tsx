import { FlashList } from '@shopify/flash-list';
import { router, useLocalSearchParams } from 'expo-router';
import { useDeferredValue, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { useNow } from '@/lib/foreground';
import { searchOrders, type OrderSort } from '@/lib/orderSearch';
import { ALL_MONTHS, allMonths, type Period } from '@/lib/summary';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { listRows, type ListRow } from './homeText';
import { MonthPicker } from './MonthPicker';
import { FoundCard } from './FoundCard';
import { OrderFilters, SORTS } from './OrderFilters';
import { OrderRow } from './OrderRow';
import { useDishItems, type OrderListRow } from './queries';
import { SearchField } from './SearchField';
import { SortPicker } from './SortPicker';
import { usePullToRefresh } from './usePullToRefresh';
import { OrdersNotices, WithOrders, type OrdersQuery } from './WithOrders';

/** What counts as a large order (paise). */
const LARGE = 50000;

/** Every order: searched, narrowed down and sorted the way the user wants to see them. */
export function OrdersScreen() {
  const { visit } = useLocalSearchParams<{ visit?: string }>();
  return (
    <WithOrders tab="orders">
      {(orders, query) => <OrdersPage key={visit} orders={orders} query={query} />}
    </WithOrders>
  );
}

function OrdersPage({ orders, query }: { orders: OrderListRow[]; query: OrdersQuery }) {
  const insets = useSafeAreaInsets();
  const room = useTabRoom();
  const dishItems = useDishItems();
  const pull = usePullToRefresh(() => Promise.all([query.refetch(), dishItems.refetch()]));
  const asOf = Math.max(useNow(), query.dataUpdatedAt);
  const months = useMemo(() => allMonths(orders, new Date(asOf)), [orders, asOf]);

  // In the address, so that Home and Insights can open the page on a month and on a name.
  const { month, find } = useLocalSearchParams<{ month?: string; find?: string }>();
  const period: Period = months.some((known) => known.month === month)
    ? (month as Period)
    : ALL_MONTHS;
  const [typed, setTyped] = useState(find ?? '');
  const [large, setLarge] = useState(false);
  const [sort, setSort] = useState<OrderSort>('newest');
  const [sheet, setSheet] = useState<'month' | 'sort' | null>(null);

  const text = useDeferredValue(typed);
  const items = dishItems.data;
  const search = useMemo(
    () => searchOrders(orders, items ?? [], { text, period, over: large ? LARGE : 0, sort }),
    [orders, items, text, period, large, sort],
  );
  const rows = useMemo(
    () => listRows(search.found, { byMonth: sort !== 'costliest' }),
    [search, sort],
  );
  const searching = text.trim() !== '';
  const narrowed = searching || large || period !== ALL_MONTHS;

  const pickMonth = (next: Period) => {
    router.setParams({ month: next });
    setSheet(null);
  };
  const clear = () => {
    setTyped('');
    setLarge(false);
    pickMonth(ALL_MONTHS);
  };
  return (
    <TabScreen
      tab="orders"
      sheet={
        sheet === 'month' ? (
          <MonthPicker all months={months} selected={period} onPick={pickMonth} />
        ) : sheet === 'sort' ? (
          <SortPicker
            selected={sort}
            onPick={(next) => {
              setSort(next);
              setSheet(null);
            }}
          />
        ) : null
      }
      onCloseSheet={() => setSheet(null)}
    >
      <View style={[styles.screen, { paddingTop: insets.top }]}>
        <FlashList
          testID="orders-list"
          showsVerticalScrollIndicator={false}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          data={rows}
          renderItem={renderRow}
          keyExtractor={({ key }) => key}
          getItemType={({ type }) => type}
          refreshControl={pull}
          ListHeaderComponent={
            <View style={styles.head}>
              <OrdersNotices query={query} />
              <Text variant="h1" weight="bold" accessibilityRole="header">
                Orders
              </Text>
              <SearchField value={typed} onChange={setTyped} />
              <OrderFilters
                period={period}
                sort={SORTS[sort]}
                large={large}
                onMonth={() => setSheet('month')}
                onSort={() => setSheet('sort')}
                onLarge={() => setLarge(!large)}
              />
              {searching && items === undefined && dishItems.isError && (
                <ProblemText>
                  Your dishes couldn’t be loaded, so only restaurants are searched.
                </ProblemText>
              )}
              {narrowed && rows.length > 0 && <FoundCard search={search} text={text} />}
            </View>
          }
          ListEmptyComponent={
            <View style={styles.none}>
              <Text variant="h3">Nothing found</Text>
              <Text tone="muted" style={styles.centred}>
                No order fits what you are looking for.
              </Text>
              <TextLink label="Show all orders" onPress={clear} />
            </View>
          }
          ListFooterComponent={<View style={{ height: room }} />}
        />
      </View>
    </TabScreen>
  );
}

function renderRow({ item }: { item: ListRow }) {
  if (item.type === 'order') return <OrderRow order={item.order} dish={item.dish} />;
  return (
    <Text
      variant="small"
      tone="muted"
      weight="semibold"
      accessibilityRole="header"
      style={styles.month}
    >
      {item.title}
    </Text>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  head: {
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.xs,
  },
  month: {
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.md,
    paddingBottom: tokens.space.xxs,
  },
  none: {
    alignItems: 'center',
    gap: tokens.space.xs,
    paddingTop: tokens.space.xxxl,
    paddingHorizontal: tokens.space.screen,
  },
  centred: { textAlign: 'center' },
});
