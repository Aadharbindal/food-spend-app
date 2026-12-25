import { router } from 'expo-router';
import { memo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { formatDate, formatMoney } from '@/lib/format';
import { Money } from '@/ui/primitives/Money';
import { ROW_RIPPLE } from '@/ui/primitives/ripple';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { DishThumb } from './DishThumb';
import { feesText, needsCheck, orderPhoto, restaurantName } from './orderText';
import type { OrderListRow } from './queries';

/** One order on Home: photo, restaurant and time, amount and fees. Opens the order. */
export const OrderRow = memo(function OrderRow({ order }: { order: OrderListRow }) {
  const name = restaurantName(order.merchant_name);
  const when = formatDate(order.ordered_at, order.ordered_at_precision);
  const check = needsCheck(order.source_invoice, order.corrected_at);
  const note = check ? 'Check this bill' : feesText(order.fee_total);
  return (
    <Pressable
      // Not `push`: a second tap must not open the order twice.
      onPress={() => router.navigate({ pathname: '/order/[id]', params: { id: order.id } })}
      accessibilityRole="button"
      accessibilityLabel={[name, when, formatMoney(order.grand_total), note]
        .filter(Boolean)
        .join(', ')}
      android_ripple={ROW_RIPPLE}
      style={styles.row}
    >
      <DishThumb category={orderPhoto(order.first_item)} />
      <View style={styles.text}>
        <Text variant="h3" numberOfLines={1}>
          {name}
        </Text>
        <Text variant="small" tone="muted">
          {when}
        </Text>
      </View>
      <View style={styles.amount}>
        <Money paise={order.grand_total} size="md" />
        {note !== null && (
          <Text variant="small" tone={check ? 'red' : 'muted'} tabular>
            {note}
          </Text>
        )}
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
    paddingHorizontal: tokens.space.lg,
  },
  text: { flex: 1 },
  /** Half the row at most, so large text wraps here before the name is gone. */
  amount: { alignItems: 'flex-end', maxWidth: '50%' },
});
