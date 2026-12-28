import { router } from 'expo-router';
import { useMemo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { DishThumb } from '@/features/orders/DishThumb';
import { orderPhoto, restaurantName } from '@/features/orders/orderText';
import type { OrderListRow } from '@/features/orders/queries';
import {
  formatCount,
  formatDate,
  formatMoney,
  formatMonthLong,
  formatRupees,
  parseMonth,
} from '@/lib/format';
import { dearestMonth, dearestOrder, longestBreak } from '@/lib/insights';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { dimmed } from '@/ui/primitives/pressed';
import { Text, type TextTone } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { statTiles } from '@/ui/StatTile';
import { tokens } from '@/ui/tokens';

/** The extremes of all the orders. */
export function Records({ orders, now }: { orders: OrderListRow[]; now: Date }) {
  const dearest = useMemo(() => dearestOrder(orders), [orders]);
  const month = useMemo(() => dearestMonth(orders, now), [orders, now]);
  const pause = useMemo(() => longestBreak(orders), [orders]);
  return (
    <View style={styles.section}>
      <SectionTitle>Your records</SectionTitle>
      <View style={styles.records}>
        {dearest && <DearestOrder order={dearest} />}
        <View style={statTiles}>
          {month && (
            <Record
              label="Costliest month"
              value={formatRupees(month.total)}
              note={`${formatMonthLong(month.month)} ${parseMonth(month.month).year}`}
            />
          )}
          {pause && (
            <Record
              label="Longest break"
              value={formatCount(pause.days, 'day')}
              tone="emerald"
              note={`${formatDate(pause.after, 'date')} to ${formatDate(pause.until, 'date')}`}
            />
          )}
        </View>
      </View>
    </View>
  );
}

/** The order that cost most, with its photo; opens it. */
function DearestOrder({ order }: { order: OrderListRow }) {
  const { id, first_item, grand_total, merchant_name, ordered_at } = order;
  const name = restaurantName(merchant_name);
  const day = formatDate(ordered_at, 'date', 'with-year');
  const amount = formatMoney(grand_total);
  return (
    <Pressable
      onPress={() => router.navigate({ pathname: '/order/[id]', params: { id } })}
      accessibilityRole="button"
      accessibilityLabel={`Most expensive order: ${amount}, ${name}, ${day}`}
      style={dimmed}
    >
      <GlassCard style={styles.dearest}>
        <DishThumb category={orderPhoto(first_item)} />
        <View style={styles.about}>
          <Text variant="caption" tone="muted">
            Most expensive order
          </Text>
          <Text variant="small" weight="semibold" numberOfLines={1}>
            {name}
          </Text>
          <Text variant="caption" tone="muted" tabular>
            {day}
          </Text>
        </View>
        <Text variant="h3" tabular>
          {amount}
        </Text>
      </GlassCard>
    </Pressable>
  );
}

type RecordProps = { label: string; value: string; note: string; tone?: TextTone };

function Record({ label, value, note, tone }: RecordProps) {
  return (
    <GlassCard style={styles.record}>
      <View accessible accessibilityLabel={`${label}: ${value}, ${note}`}>
        <Text variant="caption" tone="muted">
          {label}
        </Text>
        <Text variant="h3" tone={tone} tabular>
          {value}
        </Text>
        <Text variant="caption" tone="muted" tabular>
          {note}
        </Text>
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  records: { gap: tokens.space.xs },
  dearest: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: tokens.space.sm,
    padding: tokens.space.sm,
  },
  about: { flexGrow: 1, flexShrink: 1, flexBasis: tokens.size.budgetAmount.minWidth },
  record: { flexGrow: 1, flexBasis: 0, minWidth: 'auto', padding: tokens.space.sm },
});
