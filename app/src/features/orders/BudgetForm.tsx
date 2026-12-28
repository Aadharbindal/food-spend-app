import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { BUDGET } from '@/lib/budget';
import { formatMoney, formatRupees, parseMoney } from '@/lib/format';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { TextField } from '@/ui/primitives/TextField';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { amountText } from './corrections';

const { from, to, step } = BUDGET.slider;
const STEPS = (to - from) / step;
/** The slider's nearest place for an amount, which may lie outside it. */
const placeOf = (amount: number): number =>
  Math.max(0, Math.min(STEPS, Math.round((amount - from) / step)));
const amountAt = (place: number): number => from + place * step;

export type BudgetFormProps = {
  budget: number | null;
  /** What a month usually costs; null when no month is over yet. */
  usual: number | null;
  /** Null takes the budget away. */
  onSave: (budget: number | null) => Promise<void>;
  onClose: () => void;
};

/** In a sheet: what a month may cost, by the slider or typed. */
export function BudgetForm({ budget, usual, onSave, onClose }: BudgetFormProps) {
  const [text, setText] = useState(
    amountText(budget ?? (usual === null ? BUDGET.first : amountAt(placeOf(usual)))),
  );
  const [failed, setFailed] = useState(false);
  const amount = parseMoney(text);
  const fits = amount !== null && amount >= BUDGET.least && amount <= BUDGET.most;
  const save = (next: number | null) => {
    setFailed(false);
    onSave(next).then(onClose, () => setFailed(true));
  };
  return (
    <View style={styles.form}>
      <View>
        <SectionTitle>Your monthly budget</SectionTitle>
        {usual !== null && (
          <Text tone="muted" tabular>
            You usually spend {formatRupees(usual)} a month.
          </Text>
        )}
      </View>
      <TextField
        label="Amount in rupees"
        value={text}
        onChangeText={setText}
        keyboardType="number-pad"
        error={
          fits
            ? undefined
            : `From ${formatMoney(BUDGET.least)} to ${formatMoney(BUDGET.most)} a month.`
        }
      />
      <StepSlider
        label="Monthly budget"
        value={placeOf(amount ?? from)}
        max={STEPS}
        valueText={formatRupees(amount ?? from)}
        onChange={(place) => setText(amountText(amountAt(place)))}
      />
      <Text variant="small" tone="muted">
        Home tells you at 80% and when it is used up.
      </Text>
      {failed && <ProblemText>It couldn’t be saved on this phone. Try again.</ProblemText>}
      <View style={styles.actions}>
        <Button kind="primary" label="Save budget" disabled={!fits} onPress={() => save(amount)} />
        {budget === null ? (
          <Button kind="secondary" label="Not now" onPress={onClose} />
        ) : (
          <Button kind="secondary" label="Remove the budget" onPress={() => save(null)} />
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: tokens.space.md },
  actions: { gap: tokens.space.xs },
});
