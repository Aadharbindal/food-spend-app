import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { UtensilsCrossed } from 'lucide-react-native';
import { useMemo, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuthGate } from '@/features/auth/AuthGate';
import { useNow } from '@/lib/foreground';
import { useHideOnScroll } from '@/ui/motion/useHideOnScroll';
import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';
import { useLayoutSize } from '@/ui/useLayoutSize';

import { homeRows, type HomeRow } from './homeText';
import { HomeSummary } from './HomeSummary';
import { LoadFailed } from './LoadFailed';
import { OrderRow } from './OrderRow';
import { useDishItems, useOrders, type OrderListRow } from './queries';
import { SectionTitle } from './SectionTitle';
import { StaleBanner } from './StaleBanner';
import { usePullToRefresh } from './usePullToRefresh';

const openUpload = () => router.navigate('/upload');

/** Home (screen 4): this month's spending, then every order. */
export function HomeScreen() {
  const { signOut } = useAuthGate();
  // Until Settings has it (Task 11).
  const leaveApp = { label: 'Sign out', onPress: () => void signOut() };
  const orders = useOrders();
  if (orders.data === undefined) {
    return orders.isError ? (
      <LoadFailed
        title="Couldn’t load your orders"
        error={orders.error}
        busy={orders.isFetching}
        onRetry={() => void orders.refetch()}
        other={leaveApp}
      />
    ) : (
      <HomeLoading signOut={<TextLink {...leaveApp} />} />
    );
  }
  if (orders.data.length === 0) {
    return <HomeEmpty query={orders} signOut={<TextLink {...leaveApp} />} />;
  }
  return <HomeList orders={orders.data} query={orders} signOut={<TextLink {...leaveApp} />} />;
}

type HomeEmptyProps = {
  query: ReturnType<typeof useOrders>;
  signOut: ReactNode;
};

/** No orders yet, as far as we could read: the list may have been read before others came in. */
function HomeEmpty({ query, signOut }: HomeEmptyProps) {
  const pull = usePullToRefresh(query.refetch);
  return (
    <StateScreen
      art={<Icon icon={UtensilsCrossed} size="hero" color="muted" />}
      title="Your plate is empty"
      body="Add your Zomato invoices and see every dish, every fee, every month."
      refreshControl={pull}
      footer={
        <>
          <Button kind="primary" label="Upload invoices" onPress={openUpload} />
          {signOut}
        </>
      }
    >
      <StaleBanner query={query} />
    </StateScreen>
  );
}

type HomeListProps = HomeEmptyProps & { orders: OrderListRow[] };

function HomeList({ orders, query, signOut }: HomeListProps) {
  const insets = useSafeAreaInsets();
  const dishItems = useDishItems();
  const rows = useMemo(() => homeRows(orders), [orders]);
  const pull = usePullToRefresh(() => Promise.all([query.refetch(), dishItems.refetch()]));
  // The clock, also offline. A pull past midnight moves it on too.
  const now = Math.max(useNow(), query.dataUpdatedAt);
  // The one primary action, in reach of the thumb, and out of the way while reading down.
  const bottom = insets.bottom + tokens.space.md;
  const [button, onButtonLayout] = useLayoutSize();
  const floating = useHideOnScroll(button.height + bottom + tokens.space.xl);
  return (
    // The list starts below the status bar, and so does the spinner of a pull.
    <View style={[styles.screen, { paddingTop: insets.top }]}>
      <FlashList
        testID="home-list"
        data={rows}
        renderItem={renderRow}
        keyExtractor={({ key }) => key}
        getItemType={({ type }) => type}
        refreshControl={pull}
        onScroll={floating.onScroll}
        ListHeaderComponent={
          <View style={styles.listTop}>
            <View style={styles.banner}>
              <StaleBanner query={query} />
            </View>
            <HomeSummary orders={orders} dishItems={dishItems} asOf={now} />
            <View style={styles.listTitle}>
              <SectionTitle>Orders</SectionTitle>
            </View>
          </View>
        }
        ListFooterComponent={
          <View style={{ paddingBottom: insets.bottom + UNDER_LIST }}>{signOut}</View>
        }
      />
      <Animated.View
        testID="upload-button"
        onLayout={onButtonLayout}
        style={[styles.upload, { bottom }, floating.style]}
      >
        <UploadButton />
      </Animated.View>
    </View>
  );
}

function renderRow({ item }: { item: HomeRow }) {
  if (item.type === 'order') return <OrderRow order={item.order} />;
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

const UploadButton = () => <Button kind="primary" label="Add invoices" onPress={openUpload} />;

/**
 * Home's own shape, so nothing jumps when the orders arrive. Signing out stays possible: with an
 * old token and a poor connection the first read can take long. The upload button is where it will
 * float, but in the flow here, so that large text cannot push the two over each other.
 */
function HomeLoading({ signOut }: { signOut: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.screen, { paddingBottom: insets.bottom + tokens.space.md }]}>
      <HomeSkeleton />
      <View style={styles.loadingFooter}>
        {signOut}
        <View style={styles.loadingUpload}>
          <UploadButton />
        </View>
      </View>
    </View>
  );
}

function HomeSkeleton() {
  const insets = useSafeAreaInsets();
  return (
    <View
      accessible
      accessibilityLabel="Loading your orders"
      accessibilityState={{ busy: true }}
      style={[styles.loading, { paddingTop: insets.top + tokens.space.md }]}
    >
      <Skeleton width="30%" height={tokens.size.body.lineHeight} />
      <Skeleton width="55%" height={tokens.size.hero.lineHeight} />
      <Skeleton width="45%" height={tokens.size.small.lineHeight} />
      <Skeleton width="100%" height={tokens.size.chart.height} radius="xl" />
      <View style={styles.loadingRail}>
        <Skeleton {...tokens.size.dishCard} radius="xxl" />
        <Skeleton {...tokens.size.dishCard} radius="xxl" />
      </View>
    </View>
  );
}

/** Room for the floating button, so it never covers the end of the list. */
const UNDER_LIST = tokens.size.button + tokens.space.xxl;

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  banner: { paddingHorizontal: tokens.space.lg, marginBottom: tokens.space.md },
  listTop: { paddingTop: tokens.space.md },
  listTitle: { paddingHorizontal: tokens.space.lg, marginTop: tokens.space.xxl },
  month: {
    paddingHorizontal: tokens.space.lg,
    paddingTop: tokens.space.md,
    paddingBottom: tokens.space.xxs,
  },
  upload: { position: 'absolute', right: tokens.space.lg },
  loading: {
    flex: 1,
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.lg,
    overflow: 'hidden',
  },
  loadingFooter: {
    alignItems: 'flex-start',
    gap: tokens.space.xs,
    paddingTop: tokens.space.xs,
    paddingHorizontal: tokens.space.lg,
  },
  loadingUpload: { alignSelf: 'flex-end' },
  loadingRail: { flexDirection: 'row', gap: tokens.space.sm },
});
