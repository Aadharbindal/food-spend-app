import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import type { OrderListRow } from '@/features/orders/queries';
import { formatRupees } from '@/lib/format';
import { dishHabits } from '@/lib/insights';
import type { ItemRow } from '@/lib/summary';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { ShareRow } from '@/ui/ShareRow';
import { openDish } from './WhereItGoes';

export type DishHabitsProps = { orders: OrderListRow[]; items: ItemRow[] | undefined; now: Date };

/** The dishes ordered again and again, and what one time less a month of each saves in a year. */
export function DishHabits({ orders, items, now }: DishHabitsProps) {
  const habits = useMemo(() => dishHabits(orders, items ?? [], now), [orders, items, now]);
  if (habits.length === 0) return null;
  return (
    <View>
      <SectionTitle>One time less a month</SectionTitle>
      <Text variant="small" tone="muted" style={styles.about}>
        What that saves in a year, for the dishes you order most
      </Text>
      {habits.map(({ key, name, times, yearlySaving }) => (
        <ShareRow
          key={key}
          name={name}
          note={`${times} times in 90 days`}
          value={formatRupees(yearlySaving)}
          valueTone="emerald"
          onPress={() => openDish(key)}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({ about: { marginBottom: tokens.space.xxs } });
