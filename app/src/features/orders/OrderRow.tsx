import { router } from 'expo-router';
import { memo } from 'react';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';

import { formatDate, formatMoney } from '@/lib/format';
import type { FoundDish } from '@/lib/orderSearch';
import { Money } from '@/ui/primitives/Money';
import { ROW_RIPPLE } from '@/ui/primitives/ripple';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { DishThumb } from './DishThumb';
import { feesText, needsCheck, orderPhoto, restaurantName } from './orderText';
import type { OrderListRow } from './queries';

export type OrderRowProps = {
  order: OrderListRow;
  /** What a search found in it: the row is then about that dish. */
  dish?: FoundDish | null;
};

/** One order: photo, restaurant, day and dish, amount and fees. Opens the order. */
export const OrderRow = memo(function OrderRow({ order, dish = null }: OrderRowProps) {
  const name = restaurantName(order.merchant_name);
  const named = dish?.name ?? order.first_item;
  const about = [formatDate(order.ordered_at, 'date'), named].filter(Boolean).join(' · ');
  const amount = dish?.total ?? order.grand_total;
  const check = needsCheck(order.source_invoice, order.corrected_at);
  // Side by side, large text leaves a name no room: the amount goes under it.
  const stacked = useWindowDimensions().fontScale >= tokens.font.stackFrom;
  const note = check
    ? 'Check this bill'
    : dish === null
      ? feesText(order.fee_total)
      : `of ${formatMoney(order.grand_total)}`;
  return (
    <Pressable
      // Not `push`: a second tap must not open the order twice.
      onPress={() => router.navigate({ pathname: '/order/[id]', params: { id: order.id } })}
      accessibilityRole="button"
      accessibilityLabel={[name, about, formatMoney(amount), note].filter(Boolean).join(', ')}
      android_ripple={ROW_RIPPLE}
      style={styles.row}
    >
      <DishThumb category={orderPhoto(named)} />
      <View style={stacked ? styles.stacked : styles.columns}>
        <View style={!stacked && styles.text}>
          <Text variant="h3" numberOfLines={stacked ? 2 : 1}>
            {name}
          </Text>
          <Text variant="small" tone="muted" numberOfLines={stacked ? 2 : 1}>
            {about}
          </Text>
        </View>
        <View style={!stacked && styles.amount}>
          <Money paise={amount} size="md" />
          {note !== null && (
            <Text variant="small" tone={check ? 'red' : 'muted'} tabular>
              {note}
            </Text>
          )}
        </View>
      </View>
    </Pressable>
  );
});

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    minHeight: tokens.size.thumb + tokens.space.md,
    paddingVertical: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
  },
  columns: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  stacked: { flex: 1, gap: tokens.space.xxs },
  text: { flex: 1 },
  amount: { alignItems: 'flex-end' },
});
