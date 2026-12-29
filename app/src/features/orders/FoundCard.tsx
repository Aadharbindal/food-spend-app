import { StyleSheet, View } from 'react-native';

import { formatCount, formatMoney, formatRupees } from '@/lib/format';
import type { OrderSearch } from '@/lib/orderSearch';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import type { OrderListRow } from './queries';

export type FoundCardProps = {
  search: OrderSearch<OrderListRow>;
  text: string;
  city: string | null;
  app: string | null;
  /** Only orders with a discount were asked for, so the card says what it saved. */
  discounted: boolean;
};

/** What the orders found add up to; for a dish only the dish, not what else was ordered. */
export function FoundCard({ search, text, city, app, discounted }: FoundCardProps) {
  const { found, dishes } = search;
  const total = dishes?.total ?? search.total;
  const times = dishes?.times ?? found.length;
  return (
    <GlassCard style={styles.card}>
      <View accessible style={styles.sum}>
        <Money paise={total} size="lg" />
        <Text variant="small" tone="muted" numberOfLines={1}>
          {[
            dishes === null ? null : `on ${text.trim().toLowerCase()}`,
            city === null ? null : `in ${city}`,
            app === null ? null : `from ${app}`,
          ]
            .filter(Boolean)
            .join(' ') || 'altogether'}
        </Text>
      </View>
      <View accessible style={styles.times}>
        <Text variant="readingTitle" tabular>
          {dishes === null ? formatCount(times, 'order') : formatCount(times, 'time')}
        </Text>
        {discounted ? (
          <Text variant="small" tone="emerald" tabular>
            {formatMoney(search.saved)} saved
          </Text>
        ) : (
          <Text variant="small" tone="muted" tabular>
            {formatRupees(total / times)} on average
          </Text>
        )}
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  card: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: tokens.space.sm,
    padding: tokens.space.md,
  },
  sum: { flexGrow: 1, flexShrink: 1 },
  times: { alignItems: 'flex-end' },
});
