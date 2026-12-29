import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { inRange, type AmountRange } from '@/lib/amountRange';
import { formatCount } from '@/lib/format';
import { SectionTitle } from '@/ui/SectionTitle';
import { SheetActions } from '@/ui/SheetActions';
import { tokens } from '@/ui/tokens';

import { AmountPicker } from './AmountPicker';
import type { OrderListRow } from './queries';

const OVER: AmountRange = {
  least: 5000,
  most: 1000000,
  slider: { to: 200000, grow: 200000, step: 5000, stride: 2 },
};
/** What counts as a large order until somebody says otherwise. */
const FIRST = 50000;

export type OverFormProps = {
  /** The amount set now; 0 for none. */
  over: number;
  orders: readonly Pick<OrderListRow, 'grand_total'>[];
  /** 0 shows every order again. */
  onPick: (over: number) => void;
};

/** In a sheet: over which amount an order has to be to be shown. */
export function OverForm({ over, orders, onPick }: OverFormProps) {
  const first = over === 0 ? FIRST : over;
  const [amount, setAmount] = useState<number | null>(first);
  return (
    <View style={styles.form}>
      <SectionTitle>Orders over</SectionTitle>
      <AmountPicker
        label="Orders over"
        range={OVER}
        first={first}
        about={(least) => {
          const larger = orders.filter(({ grand_total }) => grand_total > least).length;
          return `${larger} of ${formatCount(orders.length, 'order')} cost more`;
        }}
        onChange={setAmount}
      />
      <SheetActions
        leave={{ label: 'Any amount', onPress: () => onPick(0) }}
        go={{
          label: 'Show',
          disabled: !inRange(OVER, amount),
          onPress: () => onPick(amount ?? 0),
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({ form: { gap: tokens.space.xs } });
