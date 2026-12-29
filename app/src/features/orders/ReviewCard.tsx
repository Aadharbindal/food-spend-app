import { StyleSheet } from 'react-native';

import { needsCheck } from '@/lib/sourceInvoice';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { dateOf, reviewText } from './orderText';
import type { InvoiceState } from './queries';

export type ReviewCardProps = {
  invoice: InvoiceState | null;
  /** When the user last corrected the order. */
  correctedAt: string | null;
};

/**
 * Asks for a look at a bill we are not sure we read right; what to do about it is below. The
 * user's own correction settles it.
 */
export function ReviewCard({ invoice, correctedAt }: ReviewCardProps) {
  if (correctedAt !== null) {
    return (
      <Text variant="small" tone="muted">
        You corrected this bill · {dateOf(correctedAt)}
      </Text>
    );
  }
  if (!needsCheck(invoice, correctedAt)) return null;
  return (
    <GlassCard tone="fee" style={styles.card}>
      <Text variant="h3" accessibilityRole="header">
        Check this bill
      </Text>
      <Text tone="reading">{reviewText(invoice?.review_reasons ?? [])}</Text>
      <Text tone="reading">If a number is wrong, correct it or report it below.</Text>
    </GlassCard>
  );
}

const styles = StyleSheet.create({ card: { padding: tokens.space.md, gap: tokens.space.xxs } });
