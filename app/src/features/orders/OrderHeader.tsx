import { StyleSheet } from 'react-native';

import { formatDate, formatPercent } from '@/lib/format';
import { Chip } from '@/ui/primitives/Chip';
import { Money } from '@/ui/primitives/Money';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { orderPhoto, platformName, restaurantName } from './orderText';
import { PhotoHeader } from './PhotoHeader';
import type { OrderListRow } from './queries';

/** What the top of the page needs: Home knows it before the bill is read. */
export type OrderHeading = Pick<
  OrderListRow,
  | 'platform'
  | 'merchant_name'
  | 'ordered_at'
  | 'ordered_at_precision'
  | 'grand_total'
  | 'fee_total'
  | 'first_item'
>;

/** The dish photo with the way back, then the restaurant, when, and the total. */
export function OrderHeader({ heading }: { heading: OrderHeading | null }) {
  return (
    <PhotoHeader category={orderPhoto(heading?.first_item ?? null)}>
      {heading ? <Heading {...heading} /> : <HeadingLoading />}
    </PhotoHeader>
  );
}

function Heading(order: OrderHeading) {
  const when = formatDate(order.ordered_at, order.ordered_at_precision, 'with-year');
  const feeShare = order.grand_total > 0 ? order.fee_total / order.grand_total : 0;
  return (
    <>
      <Text variant="h1" accessibilityRole="header">
        {restaurantName(order.merchant_name)}
      </Text>
      <Text variant="small" tone="reading">
        {when} · {platformName(order.platform)}
      </Text>
      <Money paise={order.grand_total} size="hero" style={styles.total} />
      {feeShare > 0 && (
        <Chip label={`${formatPercent(feeShare)} went to fees`} tone="fee" tabular />
      )}
    </>
  );
}

export function HeadingLoading() {
  return (
    <>
      <Skeleton width="70%" height={tokens.size.h1.lineHeight} />
      <Skeleton width="50%" height={tokens.size.small.lineHeight} />
      <Skeleton width="40%" height={tokens.size.hero.lineHeight} />
    </>
  );
}

const styles = StyleSheet.create({
  total: { marginTop: tokens.space.sm },
});
