import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import { restaurantName } from '@/features/orders/orderText';
import type { OrderListRow } from '@/features/orders/queries';
import { discountsOf } from '@/lib/discounts';
import { formatCount, formatMoney } from '@/lib/format';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { ShareRow } from './ShareRow';
import { SplitBar } from './SplitBar';
import { openOrders } from './WhereItGoes';

const SHOWN = 5;

/** What discounts took off a month's orders, and where; nothing in a month without one. */
export function DiscountsSection({ orders, month }: { orders: OrderListRow[]; month: string }) {
  const { saved, paid, times, places } = useMemo(() => discountsOf(orders), [orders]);
  if (saved === 0) return null;
  return (
    <View style={styles.section}>
      <SectionTitle>Discounts</SectionTitle>
      <View accessible style={styles.sum}>
        <Money paise={saved} size="hero" tone="saving" />
        <Text variant="small" tone="muted" tabular>
          saved on {times} of {formatCount(orders.length, 'order')}
        </Text>
      </View>
      <SplitBar
        parts={[
          { name: 'You paid', total: paid, colour: tokens.color.moneyBar.food },
          { name: 'Discounts took off', total: saved, colour: tokens.color.emerald },
        ]}
      />
      <View>
        {places.slice(0, SHOWN).map((place) => (
          <ShareRow
            key={place.name ?? ''}
            name={restaurantName(place.name)}
            note={`${place.times} of ${formatCount(place.orders, 'order')}`}
            value={formatMoney(place.saved)}
            valueTone="emerald"
            onPress={() => openOrders({ month, find: place.name ?? '', discount: '1' })}
          />
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  sum: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'baseline',
    columnGap: tokens.space.sm,
  },
});
