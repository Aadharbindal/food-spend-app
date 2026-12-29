import { router } from 'expo-router';
import { useMemo } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { dishCategory } from '@/lib/dishes';
import { savingTip } from '@/lib/insights';
import { formatRupees } from '@/lib/format';
import type { ItemRow } from '@/lib/summary';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { DishThumb } from './DishThumb';
import type { OrderListRow } from './queries';

export type TipCardProps = { orders: OrderListRow[]; items: ItemRow[]; now: Date };

/** The dish that costs the user most lately, and what having it once less keeps; opens the dish. */
export function TipCard({ orders, items, now }: TipCardProps) {
  const tip = useMemo(() => savingTip(orders, items, now), [orders, items, now]);
  if (tip === null) return null;
  const { key, name, less, saves, per } = tip;
  const title = `One ${name} less a ${less}`;
  const kept = formatRupees(saves);
  return (
    <Pressable
      onPress={() => router.navigate({ pathname: '/dish', params: { dish: key } })}
      accessibilityRole="button"
      accessibilityLabel={`${title} keeps about ${kept} a ${per}`}
      style={dimmed}
    >
      <GlassCard style={styles.card}>
        <DishThumb category={dishCategory(name)} />
        <View style={styles.text}>
          <Text variant="h3" numberOfLines={2}>
            {title}
          </Text>
          <Text variant="small" tone="muted">
            keeps about{' '}
            <Text variant="small" weight="semibold" tone="emerald" tabular>
              {kept}
            </Text>{' '}
            a {per}
          </Text>
        </View>
      </GlassCard>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    padding: tokens.space.sm,
  },
  text: { flex: 1 },
});
