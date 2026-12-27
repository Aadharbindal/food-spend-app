import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { formatMonthLong, parseInstant } from '@/lib/format';
import { ALL_MONTHS, monthOf, type Period } from '@/lib/summary';
import { TextLink } from '@/ui/primitives/TextLink';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { OrderRow } from './OrderRow';
import type { OrderListRow } from './queries';

const SHOWN = 5;

/** The newest orders, or those of the month picked, and the way to all of them. */
export function LatestOrders({
  orders,
  month,
}: {
  orders: OrderListRow[];
  /** Null or all months: the newest of all. */
  month: Period | null;
}) {
  const one = month !== null && month !== ALL_MONTHS;
  const theirs = one
    ? orders.filter(({ ordered_at }) => monthOf(parseInstant(ordered_at)) === month)
    : orders;
  const seeAll = () =>
    router.navigate({
      pathname: '/orders',
      // A new `visit` clears what was searched there before: all means all.
      params: { month: one ? month : ALL_MONTHS, visit: String(Date.now()) },
    });
  return (
    <View>
      <View style={styles.head}>
        <SectionTitle>{one ? `Orders in ${formatMonthLong(month)}` : 'Latest orders'}</SectionTitle>
        {theirs.length > SHOWN && (
          <TextLink plain role="link" label={`See all ${theirs.length}`} onPress={seeAll} />
        )}
      </View>
      {theirs.slice(0, SHOWN).map((order) => (
        <OrderRow key={order.id} order={order} />
      ))}
      {theirs.length === 0 && (
        <Text tone="muted" style={styles.none}>
          Nothing ordered this month.
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  head: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: tokens.size.touchTarget,
    paddingHorizontal: tokens.space.screen,
  },
  none: { paddingHorizontal: tokens.space.screen },
});
