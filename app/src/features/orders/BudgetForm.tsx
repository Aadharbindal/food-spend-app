import { Minus, Plus } from 'lucide-react-native';
import { useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { BUDGET, sliderEnd } from '@/lib/budget';
import { formatRupees, parseMoney } from '@/lib/format';
import { Button } from '@/ui/primitives/Button';
import { IconButton } from '@/ui/primitives/IconButton';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { amountText } from './corrections';

const { step, stride } = BUDGET.slider;
/** The slider's place for an amount, and the other way round. */
const placeOf = (amount: number): number => Math.round(amount / step);
const amountAt = (place: number): number => place * step;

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
  const [first] = useState(
    () => budget ?? (usual === null ? BUDGET.first : amountAt(placeOf(usual))),
  );
  const [text, setText] = useState(amountText(first));
  /** Moves only for what is typed or stepped to, never under a finger that is sliding. */
  const [end, setEnd] = useState(sliderEnd(first));
  const [failed, setFailed] = useState(false);
  const amount = parseMoney(text);
  const fits = amount !== null && amount >= BUDGET.least && amount <= BUDGET.most;
  const save = (next: number | null) => {
    setFailed(false);
    onSave(next).then(onClose, () => setFailed(true));
  };
  const most = placeOf(end);
  const place = Math.min(most, placeOf(amount ?? 0));
  const type = (typed: string) => {
    setText(typed);
    setEnd(sliderEnd(parseMoney(typed) ?? 0));
  };
  return (
    <View style={styles.form}>
      <View style={styles.head}>
        <SectionTitle>Monthly budget</SectionTitle>
        {usual !== null && (
          <Text variant="small" tone="muted" tabular>
            Usually {formatRupees(usual)}
          </Text>
        )}
      </View>
      <View>
        <View style={styles.amount}>
          <IconButton
            on="sheet"
            icon={Minus}
            label="Less"
            disabled={place === 0}
            onPress={() => type(amountText(amountAt(place - 1)))}
          />
          <AmountInput value={text} onChangeText={type} />
          <IconButton
            on="sheet"
            icon={Plus}
            label="More"
            disabled={amountAt(place) === BUDGET.most}
            onPress={() => type(amountText(amountAt(place + 1)))}
          />
        </View>
        {fits ? (
          <Text variant="small" tone="muted" tabular style={styles.under}>
            About {formatRupees(amount / DAYS)} a day
          </Text>
        ) : amount !== null && amount < BUDGET.least ? (
          <Text variant="small" tone="muted" tabular style={styles.under}>
            At least {formatRupees(BUDGET.least)}
          </Text>
        ) : (
          <View style={styles.problem}>
            <ProblemText>
              {`From ${formatRupees(BUDGET.least)} to ${formatRupees(BUDGET.most)} a month.`}
            </ProblemText>
          </View>
        )}
      </View>
      <View>
        <StepSlider
          label="Monthly budget"
          value={place}
          max={most}
          stride={stride}
          valueText={formatRupees(amount ?? 0)}
          onChange={(next) => setText(amountText(amountAt(next)))}
        />
        <View style={styles.ends}>
          {[0, end].map((side) => (
            <Text key={side} variant="small" tone="muted" tabular>
              {formatRupees(side)}
            </Text>
          ))}
        </View>
      </View>
      {failed && <ProblemText>It couldn’t be saved on this phone. Try again.</ProblemText>}
      <View style={styles.actions}>
        <View style={styles.action}>
          {budget === null ? (
            <Button kind="secondary" label="Not now" onPress={onClose} />
          ) : (
            <Button kind="secondary" label="Remove" onPress={() => save(null)} />
          )}
        </View>
        <View style={styles.action}>
          <Button kind="primary" label="Save" disabled={!fits} onPress={() => save(amount)} />
        </View>
      </View>
    </View>
  );
}

/** The amount itself, large; a tap on it types another. */
function AmountInput({ value, onChangeText }: Required<AmountInputProps>) {
  return (
    <View style={styles.typed}>
      <Text weight="bold" tone="muted" style={styles.number} maxFontSizeMultiplier={LARGEST}>
        ₹
      </Text>
      <TextInput
        accessibilityLabel="Amount in rupees"
        value={value}
        onChangeText={onChangeText}
        keyboardType="number-pad"
        maxLength={AMOUNT_LENGTH}
        maxFontSizeMultiplier={LARGEST}
        selectionColor={tokens.color.emerald}
        style={[styles.number, styles.input]}
      />
    </View>
  );
}

type AmountInputProps = Pick<TextInputProps, 'value' | 'onChangeText'>;

const LARGEST = tokens.font.maxScale.tile;
/** `100000.00` */
const AMOUNT_LENGTH = 9;
/** What a day may cost is told for a usual month. */
const DAYS = 30;

const styles = StyleSheet.create({
  form: { gap: tokens.space.xs },
  head: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'baseline',
    justifyContent: 'space-between',
    columnGap: tokens.space.sm,
  },
  amount: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  typed: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.xxs },
  number: { fontSize: tokens.size.budgetAmount.fontSize, lineHeight: undefined },
  input: {
    minWidth: tokens.size.budgetAmount.minWidth,
    padding: 0,
    color: tokens.color.bone,
    fontFamily: tokens.font.family,
    fontWeight: tokens.font.weight.extrabold,
    fontVariant: [...tokens.font.tabularNums],
  },
  under: { textAlign: 'center' },
  ends: { flexDirection: 'row', justifyContent: 'space-between' },
  problem: { alignItems: 'center' },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
  /** Side by side; under each other with large text. */
  action: { flexGrow: 1, flexBasis: tokens.size.dishCard.width },
});
