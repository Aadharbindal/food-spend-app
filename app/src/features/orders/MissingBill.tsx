import { StyleSheet } from 'react-native';

import { useOpenUpload } from '@/features/upload/useOpenUpload';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { missingBill } from './orderText';
import type { OrderDetail } from './queries';

/** Says which PDF an order still needs for its real total, and the way to add it. */
export function MissingBill({ order, invoices }: Pick<OrderDetail, 'order' | 'invoices'>) {
  const openUpload = useOpenUpload();
  const missing = missingBill(order, invoices);
  if (missing === null) return null;
  return (
    <GlassCard style={styles.card}>
      <Text variant="h3" accessibilityRole="header">
        {missing.title}
      </Text>
      <Text tone="reading">{missing.body}</Text>
      <TextLink label="Add a bill" onPress={openUpload} />
    </GlassCard>
  );
}

const styles = StyleSheet.create({ card: { padding: tokens.space.md, gap: tokens.space.xxs } });
