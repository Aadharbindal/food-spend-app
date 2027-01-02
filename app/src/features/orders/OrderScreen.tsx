import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { leave } from '@/lib/leave';
import { useSampleMode } from '@/lib/sampleMode';
import { tokens } from '@/ui/tokens';

import { LoadFailed } from './LoadFailed';
import { MissingBill } from './MissingBill';
import { OrderActions } from './OrderActions';
import { OrderBill, OrderBillLoading } from './OrderBill';
import { OrderGone } from './OrderGone';
import { OrderHeader, type OrderHeading } from './OrderHeader';
import { OrderSheets, type OpenSheet } from './OrderSheets';
import { ORDERS_QUERY_KEY, useOrder, type OrderDetail, type OrderListRow } from './queries';
import { ReviewCard } from './ReviewCard';
import { sourceInvoicesOf } from './sourceInvoicesOf';
import { StaleBanner } from './StaleBanner';
import { usePullToRefresh } from './usePullToRefresh';

/** One order (screen 5): what it cost, where the money went, and what can be done about it. */
export function OrderScreen({ id }: { id: string }) {
  const insets = useSafeAreaInsets();
  const query = useOrder(id);
  const sampled = useSampleMode();
  const known = useKnownHeading(id);
  const [sheet, setSheet] = useState<OpenSheet | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const pull = usePullToRefresh(query.refetch);
  const detail = query.data;
  useRereadListWhen(detail === null);

  if (detail === null) return <OrderGone />;
  if (detail === undefined && query.isError) {
    return (
      <LoadFailed
        title="Couldn’t load the bill"
        error={query.error}
        busy={query.isFetching}
        onRetry={() => void query.refetch()}
        other={{ label: 'Back to orders', onPress: leave }}
      />
    );
  }

  const open = (next: OpenSheet) => {
    setDone(null);
    setSheet(next);
  };
  return (
    <View style={styles.screen}>
      <View
        style={styles.screen}
        // The sheet is all there is while it is open.
        importantForAccessibility={sheet === null ? 'auto' : 'no-hide-descendants'}
      >
        <ScrollView
          showsVerticalScrollIndicator={false}
          contentContainerStyle={{ paddingBottom: insets.bottom + tokens.space.xxl }}
          refreshControl={pull}
        >
          <OrderHeader heading={detail ? headingOf(detail) : known} />
          <View style={styles.body}>
            <StaleBanner query={query} />
            {detail === undefined ? (
              <OrderBillLoading />
            ) : (
              <>
                <ReviewCard
                  invoices={sourceInvoicesOf(detail)}
                  correctedAt={detail.order.corrected_at}
                />
                {!sampled && <MissingBill order={detail.order} invoices={detail.invoices} />}
                <OrderBill detail={detail} />
                {/* Nothing can be done about an order that never was. */}
                {!sampled && (
                  <OrderActions
                    detail={detail}
                    asOf={new Date(query.dataUpdatedAt)}
                    done={done}
                    onOpen={open}
                  />
                )}
              </>
            )}
          </View>
        </ScrollView>
      </View>
      {detail !== undefined && (
        <OrderSheets
          detail={detail}
          open={sheet}
          onClose={() => setSheet(null)}
          onDone={(message) => {
            setSheet(null);
            setDone(message);
          }}
        />
      )}
    </View>
  );
}

/** What Home already read about the order, so its page opens with it at once. */
function useKnownHeading(id: string): OrderHeading | null {
  const queryClient = useQueryClient();
  const row = queryClient
    .getQueryData<OrderListRow[]>(ORDERS_QUERY_KEY)
    ?.find((order) => order.id === id);
  return row ?? null;
}

/** The list still has an order that turned out to be gone: read it again. */
function useRereadListWhen(gone: boolean): void {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (gone) void queryClient.invalidateQueries({ queryKey: ORDERS_QUERY_KEY });
  }, [gone, queryClient]);
}

function headingOf({ order, items }: OrderDetail): OrderHeading {
  return { ...order, first_item: items[0]?.raw_name ?? null };
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  body: {
    gap: tokens.space.xxl,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.lg,
  },
});
