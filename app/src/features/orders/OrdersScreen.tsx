import { FlashList } from '@shopify/flash-list';
import { router, useLocalSearchParams } from 'expo-router';
import { useCallback, useDeferredValue, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { knownCities } from '@/lib/cities';
import { savedOn } from '@/lib/discounts';
import { useNow } from '@/lib/foreground';
import { knownApps } from '@/lib/orderApps';
import { searchOrders, type OrderSort } from '@/lib/orderSearch';
import { longestKept, needsCheck, pdfKept } from '@/lib/sourceInvoice';
import { ALL_MONTHS, allMonths, type Period } from '@/lib/summary';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { ChoicePicker } from './ChoicePicker';
import { FoundCard } from './FoundCard';
import { listRows, type ListRow } from './homeText';
import { MonthPicker } from './MonthPicker';
import { ALL_APPS, ALL_CITIES, OrderFilters, SORTS } from './OrderFilters';
import { OrderRow } from './OrderRow';
import { pdfText } from './orderText';
import { OverForm } from './OverForm';
import { useDishItems, type OrderListRow } from './queries';
import { SearchField } from './SearchField';
import { SortPicker } from './SortPicker';
import { usePullToRefresh } from './usePullToRefresh';
import { OrdersNotices, WithOrders, type OrdersQuery } from './WithOrders';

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
  const now = useMemo(() => new Date(asOf), [asOf]);
  const months = useMemo(() => allMonths(orders, now), [orders, now]);

  const cities = useMemo(() => knownCities(orders), [orders]);
  const apps = useMemo(() => knownApps(orders), [orders]);
  const discounts = useMemo(() => orders.some((order) => savedOn(order) > 0), [orders]);

  const somePdf = useMemo(
    () => orders.some(({ source_invoices }) => pdfKept(source_invoices, now)),
    [orders, now],
  );
  const someCheck = useMemo(
    () => orders.some((order) => needsCheck(order.source_invoices, order.corrected_at)),
    [orders],
  );

  // In the address, so that Home, Insights and Account can open the page on what they are about.
  const address = useLocalSearchParams<{
    month?: string;
    find?: string;
    city?: string;
    discount?: string;
    pdf?: string;
  }>();
  const { month, find } = address;
  const period: Period = months.some((known) => known.month === month)
    ? (month as Period)
    : ALL_MONTHS;
  const [typed, setTyped] = useState(find ?? '');
  const [pickedCity, setCity] = useState<string | null>(address.city ?? null);
  const city = cities.some(({ name }) => name === pickedCity) ? pickedCity : null;
  const [pickedApp, setApp] = useState<string | null>(null);
  const app = apps.some(({ name }) => name === pickedApp) ? pickedApp : null;
  const [discounted, setDiscounted] = useState(address.discount !== undefined);
  const [pickedPdf, setPdf] = useState(address.pdf !== undefined);
  const withPdf = somePdf && pickedPdf;
  const [pickedCheck, setCheck] = useState(false);
  const toCheck = someCheck && pickedCheck;
  const [over, setOver] = useState(0);
  const [sort, setSort] = useState<OrderSort>('newest');
  const [sheet, setSheet] = useState<'month' | 'sort' | 'city' | 'app' | 'over' | null>(null);

  const text = useDeferredValue(typed);
  const items = dishItems.data;
  const search = useMemo(() => {
    const pdfAt = withPdf ? asOf : null;
    const filter = { text, period, city, app, discounted, over, pdfAt, toCheck, sort };
    return searchOrders(orders, items ?? [], filter);
  }, [orders, items, text, period, city, app, discounted, over, withPdf, asOf, toCheck, sort]);
  const rows = useMemo(
    () => listRows(search.found, { byMonth: sort !== 'costliest' }),
    [search, sort],
  );
  const searching = text.trim() !== '';
  const narrowed =
    searching ||
    over > 0 ||
    discounted ||
    withPdf ||
    toCheck ||
    city !== null ||
    app !== null ||
    period !== ALL_MONTHS;
  const renderRow = useCallback(
    ({ item }: { item: ListRow }) => <Row item={item} pdfAt={withPdf ? now : null} />,
    [withPdf, now],
  );

  const pickMonth = (next: Period) => {
    router.setParams({ month: next });
    setSheet(null);
  };
  const clear = () => {
    setTyped('');
    setCity(null);
    setApp(null);
    setDiscounted(false);
    setPdf(false);
    setCheck(false);
    setOver(0);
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
        ) : sheet === 'city' ? (
          <ChoicePicker
            title="City"
            all={ALL_CITIES}
            choices={cities}
            total={totalOf(orders)}
            selected={city}
            onPick={(next) => {
              setCity(next);
              setSheet(null);
            }}
          />
        ) : sheet === 'app' ? (
          <ChoicePicker
            title="App"
            all={ALL_APPS}
            choices={apps}
            total={totalOf(orders)}
            selected={app}
            onPick={(next) => {
              setApp(next);
              setSheet(null);
            }}
          />
        ) : sheet === 'over' ? (
          <OverForm
            over={over}
            orders={orders}
            onPick={(next) => {
              setOver(next);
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
                city={cities.length === 0 ? undefined : city}
                app={apps.length === 0 ? undefined : app}
                discounted={discounts ? discounted : undefined}
                pdfKept={somePdf ? withPdf : undefined}
                toCheck={someCheck ? toCheck : undefined}
                over={over}
                onMonth={() => setSheet('month')}
                onSort={() => setSheet('sort')}
                onCity={() => setSheet('city')}
                onApp={() => setSheet('app')}
                onDiscounted={() => setDiscounted(!discounted)}
                onPdfKept={() => setPdf(!withPdf)}
                onToCheck={() => setCheck(!toCheck)}
                onOver={() => setSheet('over')}
              />
              {searching && items === undefined && dishItems.isError && (
                <ProblemText>
                  Your dishes couldn’t be loaded, so only restaurants are searched.
                </ProblemText>
              )}
              {narrowed && rows.length > 0 && (
                <FoundCard
                  search={search}
                  text={text}
                  city={city}
                  app={app}
                  discounted={discounted}
                />
              )}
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

const totalOf = (orders: readonly OrderListRow[]): number =>
  orders.reduce((sum, { grand_total }) => sum + grand_total, 0);

/** `pdfAt`: the list is about the PDFs, so each order says how long its own can be opened. */
function Row({ item, pdfAt }: { item: ListRow; pdfAt: Date | null }) {
  if (item.type === 'order') {
    const kept = pdfAt && longestKept(item.order.source_invoices, pdfAt);
    const note = pdfAt && kept ? pdfText(kept, pdfAt) : undefined;
    return <OrderRow order={item.order} dish={item.dish} note={note} />;
  }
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
