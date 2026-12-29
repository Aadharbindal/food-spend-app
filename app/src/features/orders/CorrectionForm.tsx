import { Minus, Plus } from 'lucide-react-native';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { describeError } from '@/lib/errors';
import { writeMoney, parseMoney } from '@/lib/format';
import { Button } from '@/ui/primitives/Button';
import { IconButton } from '@/ui/primitives/IconButton';
import { Money } from '@/ui/primitives/Money';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextField } from '@/ui/primitives/TextField';
import { TextLink } from '@/ui/primitives/TextLink';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import {
  amountProblem,
  amountText,
  correctionOf,
  editableLines,
  priceOf,
  totalAfter,
  type EditableLine,
} from './corrections';
import type { OrderPatch, OrderWrite } from './mutations';
import type { OrderDetail } from './queries';

export type CorrectionFormProps = {
  detail: OrderDetail;
  write: OrderWrite<OrderPatch>;
  onSaved: () => void;
};

/** "Correct a value": pick the line that is wrong, then change it to match the invoice. */
export function CorrectionForm({ detail, write, onSaved }: CorrectionFormProps) {
  // By its ID, so that the line and the order total are always from the same read.
  const [lineId, setLineId] = useState<string | null>(null);
  const lines = editableLines(detail);
  const line = lines.find(({ id }) => id === lineId);
  if (line === undefined) {
    return (
      <View>
        <SectionTitle>Which value is wrong?</SectionTitle>
        {lines.map((each) => (
          <Pressable
            key={each.id}
            onPress={() => setLineId(each.id)}
            accessibilityRole="button"
            accessibilityLabel={`${each.name}, ${writeMoney(each.sign * each.amount)}`}
            style={styles.choice}
          >
            <Text style={styles.fill}>{each.name}</Text>
            <Money always paise={each.sign * each.amount} size="sm" />
          </Pressable>
        ))}
      </View>
    );
  }
  return (
    <LineForm
      line={line}
      orderTotal={detail.order.grand_total}
      write={write}
      onSaved={onSaved}
      onBack={() => {
        write.reset();
        setLineId(null);
      }}
    />
  );
}

type LineFormProps = Omit<CorrectionFormProps, 'detail'> & {
  line: EditableLine;
  orderTotal: number;
  onBack: () => void;
};

function LineForm({ line, orderTotal, write, onSaved, onBack }: LineFormProps) {
  const [quantity, setQuantity] = useState(line.quantity);
  const [text, setText] = useState(amountText(line.amount));
  const amount = parseMoney(text);
  const problem = amountProblem(orderTotal, line, amount);
  const patch = correctionOf(line, { quantity, amount });

  const changeQuantity = (next: number) => {
    setQuantity(next);
    if (line.unitPrice !== null) setText(amountText(priceOf(line.unitPrice, next)));
  };
  return (
    <View style={styles.form}>
      <View>
        <SectionTitle>{line.name}</SectionTitle>
        <Text variant="small" tone="muted">
          Change it to match the invoice.
        </Text>
      </View>
      {quantity !== null && (
        <Stepper quantity={quantity} disabled={write.busy} onChange={changeQuantity} />
      )}
      <TextField
        label={line.type === 'item' ? 'Line total in rupees' : 'Amount in rupees'}
        value={text}
        onChangeText={setText}
        keyboardType="decimal-pad"
        editable={!write.busy}
        error={problem ?? undefined}
      />
      {amount !== null && problem === null && (
        <Text weight="medium" tabular accessibilityLiveRegion="polite">
          New order total {writeMoney(totalAfter(orderTotal, line, amount))}
        </Text>
      )}
      {write.error && <ProblemText>{describeError(write.error)}</ProblemText>}
      <Button
        kind="primary"
        label="Save correction"
        disabled={patch === null || problem !== null}
        loading={write.busy}
        onPress={() => patch && write.run(patch, onSaved)}
      />
      <TextLink label="Pick another value" disabled={write.busy} onPress={onBack} />
    </View>
  );
}

type StepperProps = { quantity: number; disabled: boolean; onChange: (next: number) => void };

function Stepper({ quantity, disabled, onChange }: StepperProps) {
  return (
    <View style={styles.stepper}>
      <Text style={styles.fill}>Quantity</Text>
      <IconButton
        on="sheet"
        icon={Minus}
        label="One less"
        disabled={disabled || quantity <= 1}
        onPress={() => onChange(quantity - 1)}
      />
      <Text variant="h3" tabular accessibilityLiveRegion="polite" style={styles.quantity}>
        {quantity}
      </Text>
      <IconButton
        on="sheet"
        icon={Plus}
        label="One more"
        disabled={disabled}
        onPress={() => onChange(quantity + 1)}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: tokens.space.md },
  fill: { flex: 1 },
  choice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.field,
    paddingVertical: tokens.space.xs,
    borderBottomWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  quantity: { minWidth: tokens.space.xxl, textAlign: 'center' },
});
