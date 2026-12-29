import { useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import { useFeeCharges, type OrderListRow } from '@/features/orders/queries';
import { formatPercent, formatRupees } from '@/lib/format';
import { Money } from '@/ui/primitives/Money';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { SplitBar } from '@/ui/SplitBar';
import { tokens } from '@/ui/tokens';

import { feeParts } from './feeParts';

const COLOURS = [tokens.color.red, tokens.color.porcelain, tokens.color.slate];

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
          <SplitBar
            parts={parts.map((part, index) => ({
              ...part,
              colour: COLOURS[index] ?? tokens.color.grabber,
            }))}
          />
        ) : charges.isError ? (
          <ProblemText>What the fees were for couldn’t be loaded.</ProblemText>
        ) : (
          <Skeleton width="100%" height={tokens.size.touchTarget} />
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
});
