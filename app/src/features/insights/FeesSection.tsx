import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import { useFeeCharges, type OrderListRow } from '@/features/orders/queries';
import { formatPercent, formatRupees } from '@/lib/format';
import { Money } from '@/ui/primitives/Money';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { feeParts, type FeePart } from './feeParts';

const COLOURS = [
  tokens.color.red,
  tokens.color.moneyBar.food,
  tokens.color.moneyBar.tax,
  tokens.color.grabber,
];

/** What a month's orders cost on top of the food, and for what. */
export function FeesSection({ orders }: { orders: OrderListRow[] }) {
  const charges = useFeeCharges();
  const fees = orders.reduce((total, { fee_total }) => total + fee_total, 0);
  const paid = orders.reduce((total, { grand_total }) => total + grand_total, 0);
  const parts = useMemo(
    () => charges.data && feeParts(charges.data, new Set(orders.map(({ id }) => id))),
    [charges.data, orders],
  );
  return (
    <View style={styles.section}>
      <SectionTitle>Fees</SectionTitle>
      <View accessible style={styles.sum}>
        <Money paise={fees} size="hero" />
        {fees > 0 && paid > 0 && (
          <Text variant="small" weight="semibold" tone="red" tabular>
            {formatPercent(fees / paid)} of what you paid, {formatRupees(fees / orders.length)} an
            order
          </Text>
        )}
      </View>
      {fees > 0 &&
        (parts ? (
          <Parts parts={parts} />
        ) : charges.isError ? (
          <ProblemText>What the fees were for couldn’t be loaded.</ProblemText>
        ) : (
          <Skeleton width="100%" height={tokens.size.moneyBar.thick} />
        ))}
    </View>
  );
}

function Parts({ parts }: { parts: FeePart[] }) {
  return (
    <View>
      <View
        style={styles.bar}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {parts.map(({ name, total }, index) => (
          <View
            key={name}
            style={{ flexGrow: Math.max(0, total), backgroundColor: COLOURS[index] }}
          />
        ))}
      </View>
      {parts.map(({ name, total }, index) => (
        <View key={name} accessible style={styles.part}>
          <View style={[styles.swatch, { backgroundColor: COLOURS[index] }]} />
          <Text style={styles.name}>{name}</Text>
          <Money paise={total} size="md" />
        </View>
      ))}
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
  bar: {
    flexDirection: 'row',
    gap: tokens.space.xxs / 2,
    height: tokens.size.moneyBar.thick,
    marginBottom: tokens.space.xs,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
  },
  part: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    minHeight: tokens.size.pill,
  },
  swatch: {
    width: tokens.size.swatch,
    height: tokens.size.swatch,
    borderRadius: tokens.radius.xs / 2,
  },
  name: { flex: 1 },
});
