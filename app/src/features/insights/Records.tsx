import { router } from 'expo-router';
import { useMemo } from 'react';
import { View } from 'react-native';

import { restaurantName } from '@/features/orders/orderText';
import type { OrderListRow } from '@/features/orders/queries';
import { formatCount, formatDate, formatMoney } from '@/lib/format';
import { dearestOrder, longestBreak } from '@/lib/insights';
import { SectionTitle } from '@/ui/SectionTitle';

import { ShareRow } from './ShareRow';

/** The extremes of all the orders. */
export function Records({ orders }: { orders: OrderListRow[] }) {
  const dearest = useMemo(() => dearestOrder(orders), [orders]);
  const pause = useMemo(() => longestBreak(orders), [orders]);
  return (
    <View>
      <SectionTitle>Your records</SectionTitle>
      {dearest && (
        <ShareRow
          name="Most expensive order"
          note={`${restaurantName(dearest.merchant_name)}, ${formatDate(dearest.ordered_at, 'date', 'with-year')}`}
          value={formatMoney(dearest.grand_total)}
          onPress={() => router.navigate({ pathname: '/order/[id]', params: { id: dearest.id } })}
        />
      )}
      {pause > 0 && (
        <ShareRow
          name="Longest break"
          note="Without a single order"
          value={formatCount(pause, 'day')}
          valueTone="emerald"
        />
      )}
    </View>
  );
}
