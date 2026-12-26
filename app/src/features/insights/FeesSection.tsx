import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import { periodName } from '@/features/orders/homeText';
import { useFeeCharges, type OrderListRow } from '@/features/orders/queries';
import { formatPercent, parseInstant } from '@/lib/format';
import { monthOf } from '@/lib/summary';
import { Money } from '@/ui/primitives/Money';
import { Pill } from '@/ui/primitives/Pill';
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

export type FeesSectionProps = { orders: OrderListRow[]; month: string; onPickMonth: () => void };

/** What a month's orders cost on top of the food, and for what. */
export function FeesSection({ orders, month, onPickMonth }: FeesSectionProps) {
  const charges = useFeeCharges();
  const theirs = useMemo(
    () => orders.filter(({ ordered_at }) => monthOf(parseInstant(ordered_at)) === month),
    [orders, month],
  );
  const fees = theirs.reduce((total, { fee_total }) => total + fee_total, 0);
  const paid = theirs.reduce((total, { grand_total }) => total + grand_total, 0);
  const parts = useMemo(
    () => charges.data && feeParts(charges.data, new Set(theirs.map(({ id }) => id))),
    [charges.data, theirs],
  );
  return (
    <View style={styles.section}>
      <View style={styles.head}>
        <SectionTitle>Fees</SectionTitle>
        <Pill opens label={periodName(month)} hint="pick a month" onPress={onPickMonth} />
      </View>
      <View accessible style={styles.sum}>
        <Money paise={fees} size="hero" />
        {fees > 0 && paid > 0 && (
          <Text variant="small" weight="semibold" tone="red" tabular>
            {formatPercent(fees / paid)} of what you paid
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
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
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
