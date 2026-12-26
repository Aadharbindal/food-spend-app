import { ArrowLeft } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dishImage } from '@/lib/dishes';
import { formatDate, formatPercent } from '@/lib/format';
import { leave } from '@/lib/leave';
import { Chip } from '@/ui/primitives/Chip';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { IconButton } from '@/ui/primitives/IconButton';
import { Money } from '@/ui/primitives/Money';
import { Photo } from '@/ui/primitives/Photo';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { alpha, tokens } from '@/ui/tokens';
import { PlainPlate } from '@/ui/visuals/PlainPlate';

import { orderPhoto, platformName, restaurantName } from './orderText';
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

/** The photo fades into the page, so the name under it stays readable. */
const SHADE = [alpha(tokens.color.ink, 0.35), alpha(tokens.color.ink, 0), tokens.color.ink];
const SHADE_AT = [0, 0.4, 1];

/** The dish photo with the way back, then the restaurant, when, and the total. */
export function OrderHeader({ heading }: { heading: OrderHeading | null }) {
  const insets = useSafeAreaInsets();
  const photo = orderPhoto(heading?.first_item ?? null);
  return (
    <View>
      <View style={styles.photo}>
        {photo === null ? <PlainPlate /> : <Photo source={dishImage(photo)} />}
        <GradientFill colors={SHADE} positions={SHADE_AT} />
      </View>
      {/* Before the words, as screen readers go through it. */}
      <View style={[styles.back, { top: insets.top + tokens.space.xs }]}>
        <IconButton icon={ArrowLeft} label="Back" onPress={leave} />
      </View>
      <View style={styles.text}>{heading ? <Heading {...heading} /> : <HeadingLoading />}</View>
    </View>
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

function HeadingLoading() {
  return (
    <>
      <Skeleton width="70%" height={tokens.size.h1.lineHeight} />
      <Skeleton width="50%" height={tokens.size.small.lineHeight} />
      <Skeleton width="40%" height={tokens.size.hero.lineHeight} />
    </>
  );
}

const styles = StyleSheet.create({
  photo: { height: tokens.size.orderPhoto, backgroundColor: tokens.color.graphite },
  /** The words start on the faded foot of the photo. */
  text: {
    marginTop: -tokens.space.xxxl,
    paddingHorizontal: tokens.space.screen,
    gap: tokens.space.xxs,
  },
  total: { marginTop: tokens.space.sm },
  /** Its dark circle shows on the photo, so it keeps clear of the screen's edge. */
  back: { position: 'absolute', left: tokens.space.xxs },
});
