import type { UseQueryResult } from '@tanstack/react-query';
import { router } from 'expo-router';
import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { GuideLink } from '@/features/settings/GuideLink';
import type { Tab } from '@/features/tabs/TabBar';
import { TabScreen } from '@/features/tabs/TabScreen';
import { UploadsLine } from '@/features/upload/UploadsLine';
import { sampleMode } from '@/lib/sampleMode';
import { Button } from '@/ui/primitives/Button';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';
import { LaidTable } from '@/ui/visuals/LaidTable';

import { LoadFailed } from './LoadFailed';
import { useOrders, type OrderListRow } from './queries';
import { StaleBanner } from './StaleBanner';
import { usePullToRefresh } from './usePullToRefresh';

const openUpload = () => router.navigate('/upload');

export type OrdersQuery = UseQueryResult<OrderListRow[]>;

export type WithOrdersProps = {
  tab: Tab;
  /** The tab's page; there is at least one order. */
  children: (orders: OrderListRow[], query: OrdersQuery) => ReactNode;
};

/** A tab about the user's orders: until there are any, it says why not. */
export function WithOrders({ tab, children }: WithOrdersProps) {
  const query = useOrders();
  const { data } = query;
  if (data !== undefined && data.length > 0) return children(data, query);
  return (
    <TabScreen tab={tab} docked>
      {data !== undefined ? (
        <NoOrders query={query} />
      ) : query.isError ? (
        <LoadFailed
          title="Couldn’t load your orders"
          error={query.error}
          busy={query.isFetching}
          onRetry={() => void query.refetch()}
        >
          <UploadsLine onPress={openUpload} />
        </LoadFailed>
      ) : (
        <OrdersLoading />
      )}
    </TabScreen>
  );
}

/** No orders yet, as far as we could read: the list may have been read before others came in. */
function NoOrders({ query }: { query: OrdersQuery }) {
  return (
    <StateScreen
      art={<LaidTable />}
      title="Your plate is empty"
      body="Add your first Zomato, Swiggy or Toing invoice and see every dish, fee and month."
      refreshControl={usePullToRefresh(query.refetch)}
      footer={
        <>
          <Button kind="primary" label="Add invoices" onPress={openUpload} />
          <Button
            kind="secondary"
            label="Look around with sample orders"
            onPress={sampleMode.start}
          />
          <GuideLink />
        </>
      }
    >
      <OrdersNotices query={query} />
    </StateScreen>
  );
}

/** What there is to say above the numbers, or under the empty plate; often nothing. */
export function OrdersNotices({ query }: { query: OrdersQuery }) {
  return (
    <View style={styles.notices}>
      <StaleBanner query={query} />
      <UploadsLine onPress={openUpload} />
    </View>
  );
}

/** The shape of a tab, so that little jumps when the orders arrive. */
function OrdersLoading() {
  const insets = useSafeAreaInsets();
  return (
    <View
      accessible
      accessibilityLabel="Loading your orders"
      accessibilityState={{ busy: true }}
      style={[styles.loading, { paddingTop: insets.top + tokens.space.md }]}
    >
      <Skeleton width="45%" height={tokens.size.h1.lineHeight} />
      <Skeleton width="55%" height={tokens.size.hero.lineHeight} />
      <Skeleton width="100%" height={tokens.size.plates.height} radius="xl" />
      <View style={styles.loadingRow}>
        <Skeleton {...tokens.size.dishCard} radius="xxl" />
        <Skeleton {...tokens.size.dishCard} radius="xxl" />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  notices: { gap: tokens.space.xs },
  loading: {
    flex: 1,
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    overflow: 'hidden',
  },
  loadingRow: { flexDirection: 'row', gap: tokens.space.sm },
});
