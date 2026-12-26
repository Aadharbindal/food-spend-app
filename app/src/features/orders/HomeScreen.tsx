import { FlashList } from '@shopify/flash-list';
import { router } from 'expo-router';
import { Settings, UtensilsCrossed } from 'lucide-react-native';
import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { GuideLink } from '@/features/settings/GuideLink';
import { UploadsLine } from '@/features/upload/UploadsLine';
import { useNow } from '@/lib/foreground';
import { useHideOnScroll } from '@/ui/motion/useHideOnScroll';
import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { IconButton } from '@/ui/primitives/IconButton';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';
import { useLayoutSize } from '@/ui/useLayoutSize';

import { homeRows, type HomeRow } from './homeText';
import { HomeSummary } from './HomeSummary';
import { LoadFailed } from './LoadFailed';
import { OrderRow } from './OrderRow';
import { useDishItems, useOrders, type OrderListRow } from './queries';
import { StaleBanner } from './StaleBanner';
import { usePullToRefresh } from './usePullToRefresh';

const openUpload = () => router.navigate('/upload');
/** Signing out is in there too, so every state of Home leads to it. */
const toSettings = { label: 'Settings', onPress: () => router.navigate('/settings') };

/** Home (screen 4): this month's spending, then every order. */
export function HomeScreen() {
  const orders = useOrders();
  if (orders.data === undefined) {
    return orders.isError ? (
      <LoadFailed
        title="Couldn’t load your orders"
        error={orders.error}
        busy={orders.isFetching}
        onRetry={() => void orders.refetch()}
        other={toSettings}
      >
        <UploadsLine onPress={openUpload} />
      </LoadFailed>
    ) : (
      <HomeLoading />
    );
  }
  if (orders.data.length === 0) {
    return <HomeEmpty query={orders} />;
  }
  return <HomeList orders={orders.data} query={orders} />;
}

type HomeEmptyProps = { query: ReturnType<typeof useOrders> };

/** No orders yet, as far as we could read: the list may have been read before others came in. */
function HomeEmpty({ query }: HomeEmptyProps) {
  const insets = useSafeAreaInsets();
  const pull = usePullToRefresh(query.refetch);
  return (
    <View style={styles.screen}>
      <StateScreen
        art={<Icon icon={UtensilsCrossed} size="hero" color="muted" />}
        title="Your plate is empty"
        body="Add your Zomato invoices and see every dish, every fee, every month."
        refreshControl={pull}
        footer={
          <>
            <Button kind="primary" label="Upload invoices" onPress={openUpload} />
            <GuideLink />
          </>
        }
      >
        <Notices query={query} />
      </StateScreen>
      <View style={[styles.corner, { top: insets.top + tokens.space.xs }]}>
        <SettingsButton />
      </View>
    </View>
  );
}

/** What Home has to say above its numbers, or under its empty plate; often nothing. */
function Notices({ query }: HomeEmptyProps) {
  return (
    <View style={styles.notices}>
      <StaleBanner query={query} />
      <UploadsLine onPress={openUpload} />
    </View>
  );
}

type HomeListProps = HomeEmptyProps & { orders: OrderListRow[] };

function HomeList({ orders, query }: HomeListProps) {
  const insets = useSafeAreaInsets();
  const dishItems = useDishItems();
  const rows = useMemo(() => homeRows(orders), [orders]);
  const pull = usePullToRefresh(() => Promise.all([query.refetch(), dishItems.refetch()]));
  // The clock, also offline. A pull past midnight moves it on too.
  const now = Math.max(useNow(), query.dataUpdatedAt);
  // The one primary action, in reach of the thumb, and out of the way while reading down.
  const bottom = insets.bottom + tokens.space.md;
  const [button, onButtonLayout] = useLayoutSize();
  const [notices, onNoticesLayout] = useLayoutSize();
  const floating = useHideOnScroll(button.height + bottom + tokens.space.xl);
  return (
    // The list starts below the status bar, and so does the spinner of a pull.
    <View style={[styles.screen, { paddingTop: insets.top }]}>
      <FlashList
        showsVerticalScrollIndicator={false}
        testID="home-list"
        data={rows}
        renderItem={renderRow}
        keyExtractor={({ key }) => key}
        getItemType={({ type }) => type}
        refreshControl={pull}
        onScroll={floating.onScroll}
        ListHeaderComponent={
          <View>
            <View style={[styles.banner, notices.height > 0 && styles.bannerShown]}>
              <View testID="home-notices" onLayout={onNoticesLayout}>
                <Notices query={query} />
              </View>
            </View>
            <HomeSummary
              orders={orders}
              dishItems={dishItems}
              asOf={now}
              corner={<SettingsButton />}
            />
            <View style={styles.listTitle}>
              <SectionTitle>Orders</SectionTitle>
            </View>
          </View>
        }
        ListFooterComponent={<View style={{ paddingBottom: insets.bottom + UNDER_LIST }} />}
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

const SettingsButton = () => <IconButton icon={Settings} {...toSettings} />;

/**
 * Home's own shape, so nothing jumps when the orders arrive. Settings can be opened meanwhile:
 * with an old token and a poor connection the first read can take long. The upload button is where
 * it will float, but in the flow here, so that large text cannot push it over anything.
 */
function HomeLoading() {
  const insets = useSafeAreaInsets();
  return (
    <View
      style={[
        styles.screen,
        {
          paddingTop: insets.top,
          paddingBottom: insets.bottom + tokens.space.md,
        },
      ]}
    >
      <View style={styles.loadingTop}>
        <Skeleton width="30%" height={tokens.size.body.lineHeight} />
        <SettingsButton />
      </View>
      <HomeSkeleton />
      <View style={styles.loadingUpload}>
        <UploadButton />
      </View>
    </View>
  );
}

function HomeSkeleton() {
  return (
    <View
      accessible
      accessibilityLabel="Loading your orders"
      accessibilityState={{ busy: true }}
      style={styles.loading}
    >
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
  corner: { position: 'absolute', right: tokens.space.corner },
  banner: { paddingHorizontal: tokens.space.screen },
  /** Only with a notice in it: the month is at the very top otherwise. */
  bannerShown: { paddingVertical: tokens.space.xs },
  notices: { gap: tokens.space.xs },
  listTitle: { paddingHorizontal: tokens.space.screen, marginTop: tokens.space.xxl },
  month: {
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.md,
    paddingBottom: tokens.space.xxs,
  },
  upload: { position: 'absolute', right: tokens.space.screen },
  loading: {
    flex: 1,
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    overflow: 'hidden',
  },
  loadingTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingLeft: tokens.space.screen,
    // Where the settings button is once the orders are there.
    paddingRight: tokens.space.corner,
  },
  loadingUpload: {
    alignSelf: 'flex-end',
    paddingTop: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
  },
  loadingRail: { flexDirection: 'row', gap: tokens.space.sm },
});
