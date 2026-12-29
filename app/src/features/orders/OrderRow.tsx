import { router } from 'expo-router';
import { memo } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { formatDate, formatMoney } from '@/lib/format';
import type { FoundDish } from '@/lib/orderSearch';
import { needsCheck } from '@/lib/sourceInvoice';
import { Money } from '@/ui/primitives/Money';
import { PressableRow } from '@/ui/primitives/PressableRow';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { DishThumb } from './DishThumb';
import { feesText, orderPhoto, restaurantName, savedText } from './orderText';
import type { OrderListRow } from './queries';

export type OrderRowProps = {
  order: OrderListRow;
  /** What a search found in it: the row is then about that dish. */
  dish?: FoundDish | null;
  /** Said instead of what it saved or its fees. */
  note?: string;
};

/** One order: photo, restaurant, day and dish, amount and what it saved, or its fees. Opens the order. */
export const OrderRow = memo(function OrderRow({ order, dish = null, note: said }: OrderRowProps) {
  const name = restaurantName(order.merchant_name);
  const named = dish?.name ?? order.first_item;
  const about = [formatDate(order.ordered_at, 'date'), named].filter(Boolean).join(' · ');
  const amount = dish?.total ?? order.grand_total;
  const check = needsCheck(order.source_invoices, order.corrected_at);
  // Its amount is no more than fees, so that comes before what is said of other orders.
  const noFood = order.completeness === 'fees_only';
  // Side by side, large text leaves a name no room: the amount goes under it.
  const stacked = useWindowDimensions().fontScale >= tokens.font.stackFrom;
  const saved = check || noFood || said !== undefined || dish !== null ? null : savedText(order);
  const note = check
    ? 'Check this bill'
    : noFood
      ? 'Food bill missing'
      : (said ??
        (dish === null
          ? (saved ?? feesText(order.fee_total))
          : `of ${formatMoney(order.grand_total)}`));
  return (
    <PressableRow
      // Not `push`: a second tap must not open the order twice.
      onPress={() => router.navigate({ pathname: '/order/[id]', params: { id: order.id } })}
      accessibilityRole="button"
      accessibilityLabel={[name, about, formatMoney(amount), note].filter(Boolean).join(', ')}
      edgeToEdge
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
            <Text
              variant="small"
              tone={check ? 'red' : saved === null ? 'muted' : 'emerald'}
              tabular
            >
              {note}
            </Text>
          )}
        </View>
      </View>
    </PressableRow>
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
