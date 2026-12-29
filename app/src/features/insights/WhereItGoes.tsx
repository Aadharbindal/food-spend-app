import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { restaurantName } from '@/features/orders/orderText';
import type { OrderListRow, useDishItems } from '@/features/orders/queries';
import { cityTotals } from '@/lib/cities';
import { placesOf } from '@/lib/dishStats';
import { formatCount, formatMoney } from '@/lib/format';
import { dishTotals } from '@/lib/summary';
import { Pill } from '@/ui/primitives/Pill';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { ShareRow } from '@/ui/ShareRow';

const SHOWN = 5;

type Row = { key: string; name: string; total: number; times: number; onPress?: () => void };

export const openDish = (dish: string) => router.navigate({ pathname: '/dish', params: { dish } });

/** The month's orders of one place, or in one city, or with a discount. */
export const openOrders = (about: {
  month: string;
  find?: string;
  city?: string;
  discount?: '1';
}) =>
  router.navigate({
    pathname: '/orders',
    // A new `visit` clears what was searched there before.
    params: { ...about, visit: String(Date.now()) },
  });

export type WhereItGoesProps = {
  /** The month's. */
  orders: OrderListRow[];
  month: string;
  /** Whether there are cities to tell apart. */
  cities: boolean;
  dishItems: ReturnType<typeof useDishItems>;
};

/** Which restaurants, dishes or cities a month's money went to. */
export function WhereItGoes({ orders, month, cities, dishItems }: WhereItGoesProps) {
  const [by, setBy] = useState<'places' | 'dishes' | 'cities'>('places');
  const items = dishItems.data;
  const rows = useMemo<Row[] | null>(() => {
    if (by === 'dishes') {
      if (items === undefined) return null;
      return dishTotals(items, new Set(orders.map(({ id }) => id))).map(
        ({ key, name, total, count }) => ({
          key,
          name,
          total,
          times: count,
          onPress: () => openDish(key),
        }),
      );
    }
    if (by === 'cities') {
      return cityTotals(orders).map(({ name, ...city }) => ({
        ...city,
        key: name ?? '',
        name: name ?? 'City not known',
        onPress: name === null ? undefined : () => openOrders({ month, city: name }),
      }));
    }
    return placesOf(
      orders.map(({ merchant_name, grand_total }) => ({ merchant_name, spent: grand_total })),
    ).map(({ name, total, times }) => ({
      key: name ?? '',
      name: restaurantName(name),
      total,
      times,
      onPress: () => openOrders({ month, find: name ?? '' }),
    }));
  }, [by, items, orders, month]);
  const most = Math.max(1, rows?.[0]?.total ?? 0);
  return (
    <View style={styles.section}>
      <SectionTitle>Where it went</SectionTitle>
      <View style={styles.choice}>
        <Pill label="Restaurants" selected={by === 'places'} onPress={() => setBy('places')} />
        <Pill label="Dishes" selected={by === 'dishes'} onPress={() => setBy('dishes')} />
        {cities && (
          <Pill label="Cities" selected={by === 'cities'} onPress={() => setBy('cities')} />
        )}
      </View>
      <View>
        {rows ? (
          rows
            .slice(0, SHOWN)
            .map(({ key, name, total, times, onPress }) => (
              <ShareRow
                key={key}
                name={name}
                note={formatCount(times, 'order')}
                value={formatMoney(total)}
                share={total / most}
                onPress={onPress}
              />
            ))
        ) : dishItems.isError ? (
          <ProblemText>Your dishes couldn’t be loaded.</ProblemText>
        ) : (
          <Skeleton width="100%" height={tokens.size.touchTarget * 2} />
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  choice: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
});
