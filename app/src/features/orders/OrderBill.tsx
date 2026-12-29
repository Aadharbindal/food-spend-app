import { StyleSheet, View } from 'react-native';

import { dishCategory } from '@/lib/dishes';
import { formatCount, formatMoney } from '@/lib/format';
import { Money } from '@/ui/primitives/Money';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text, type TextTone } from '@/ui/primitives/Text';
import { PartRows, type Part } from '@/ui/PartRows';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { DishThumb } from './DishThumb';
import { billLines, itemNote, type BillLine, type BillTone } from './orderText';
import type { OrderDetail } from './queries';

/** Where the money went: its parts, the dishes and the bill line by line. */
export function OrderBill({ detail }: { detail: OrderDetail }) {
  const { order, items } = detail;
  return (
    <>
      <PartRows
        parts={partsOf(order)}
        whole={order.item_total + order.fee_total + order.tax_total}
      />
      {items.length > 0 && (
        <View style={styles.section}>
          <SectionTitle>{formatCount(items.length, 'dish', 'dishes')}</SectionTitle>
          {items.map((item) => (
            <DishRow key={item.id} item={item} />
          ))}
        </View>
      )}
      <View style={styles.section}>
        <SectionTitle>The bill</SectionTitle>
        {billLines(detail).map(({ key, ...line }) => (
          <BillRow key={key} {...line} />
        ))}
        <View accessible style={[styles.line, styles.total]}>
          <Text variant="h3" style={styles.name}>
            Total paid
          </Text>
          <Money paise={order.grand_total} size="lg" />
        </View>
      </View>
    </>
  );
}

function partsOf(order: OrderDetail['order']): Part[] {
  const parts: Part[] = [
    { name: 'Food', total: order.item_total, tone: 'food' },
    { name: 'Fees', total: order.fee_total, tone: 'fee' },
    { name: 'Tax', total: order.tax_total, tone: 'tax' },
    { name: 'Discount', total: order.discount_total, tone: 'saving' },
  ];
  return parts.filter(({ total }) => total !== 0);
}

function DishRow({ item }: { item: OrderDetail['items'][number] }) {
  const note = itemNote(item);
  return (
    <View accessible style={styles.dish}>
      <DishThumb category={dishCategory(item.raw_name)} />
      <View style={styles.name}>
        <Text variant="h3" weight="semibold" numberOfLines={2}>
          {item.raw_name}
        </Text>
        {note !== '' && (
          <Text variant="small" tone="muted" tabular>
            {note}
          </Text>
        )}
      </View>
      <Money paise={item.line_total} size="md" />
    </View>
  );
}

const TONE: Record<BillTone, { name: TextTone; amount: TextTone }> = {
  plain: { name: 'reading', amount: 'bone' },
  quiet: { name: 'muted', amount: 'muted' },
  fee: { name: 'reading', amount: 'red' },
  saving: { name: 'reading', amount: 'emerald' },
};

function BillRow({ name, amount, tone }: Omit<BillLine, 'key'>) {
  return (
    <View accessible style={styles.line}>
      <Text tone={TONE[tone].name} style={styles.name}>
        {name}
      </Text>
      <Text weight="semibold" tone={TONE[tone].amount} tabular>
        {formatMoney(amount)}
      </Text>
    </View>
  );
}

/** Only the bill is still to come: the top of the page is there already. */
export function OrderBillLoading() {
  return (
    <View
      accessible
      accessibilityLabel="Loading the bill"
      accessibilityState={{ busy: true }}
      style={styles.section}
    >
      <Skeleton width="100%" height={tokens.size.thumb} radius="md" />
      <Skeleton width="100%" height={tokens.size.thumb} radius="md" />
      <Skeleton width="100%" height={tokens.size.thumb} radius="md" />
      <Skeleton width="60%" height={tokens.size.body.lineHeight} />
    </View>
  );
}

const styles = StyleSheet.create({
  section: { gap: tokens.space.sm },
  dish: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  name: { flex: 1 },
  line: { flexDirection: 'row', alignItems: 'baseline', gap: tokens.space.md },
  total: {
    marginTop: tokens.space.xxs,
    paddingTop: tokens.space.sm,
    borderTopWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
});
