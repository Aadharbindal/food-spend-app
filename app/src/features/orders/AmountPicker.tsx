import { Minus, Plus } from 'lucide-react-native';
import { useState } from 'react';
import { StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import { inRange, sliderEnd, type AmountRange } from '@/lib/amountRange';
import { formatRupees, parseMoney } from '@/lib/format';
import { IconButton } from '@/ui/primitives/IconButton';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { amountText } from './corrections';

export type AmountPickerProps = {
  /** What it sets, for screen readers. */
  label: string;
  range: AmountRange;
  first: number;
  /** What an amount in the range means. */
  about: (amount: number) => string;
  /** After the range in what a wrong amount is told: "From ₹50 to ₹10,000 a month." */
  per?: string;
  /** Null for what is no amount; it may also be out of the range (`inRange`). */
  onChange: (amount: number | null) => void;
};

/** An amount by the slider, by a step, or typed. */
export function AmountPicker({
  label,
  range,
  first,
  about,
  per = '',
  onChange,
}: AmountPickerProps) {
  const { least, most, slider } = range;
  /** The slider's place for an amount, and the other way round. */
  const placeOf = (amount: number): number => Math.round(amount / slider.step);
  const amountAt = (place: number): number => place * slider.step;

  const [text, setText] = useState(amountText(first));
  /** Moves only for what is typed or stepped to, never under a finger that is sliding. */
  const [end, setEnd] = useState(sliderEnd(range, first));
  const amount = parseMoney(text);
  const last = placeOf(end);
  const place = Math.min(last, placeOf(amount ?? 0));
  const show = (next: string) => {
    setText(next);
    onChange(parseMoney(next));
  };
  const type = (typed: string) => {
    show(typed);
    setEnd(sliderEnd(range, parseMoney(typed) ?? 0));
  };
  return (
    <>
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
            disabled={amountAt(place) === most}
            onPress={() => type(amountText(amountAt(place + 1)))}
          />
        </View>
        {inRange(range, amount) || (amount !== null && amount < least) ? (
          <Text variant="small" tone="muted" tabular style={styles.under}>
            {amount < least ? `At least ${formatRupees(least)}` : about(amount)}
          </Text>
        ) : (
          <View style={styles.problem}>
            <ProblemText>{`From ${formatRupees(least)} to ${formatRupees(most)}${per}.`}</ProblemText>
          </View>
        )}
      </View>
      <View>
        <StepSlider
          label={label}
          value={place}
          max={last}
          stride={slider.stride}
          valueText={formatRupees(amount ?? 0)}
          onChange={(next) => show(amountText(amountAt(next)))}
        />
        <View style={styles.ends}>
          {[0, end].map((side) => (
            <Text key={side} variant="small" tone="muted" tabular>
              {formatRupees(side)}
            </Text>
          ))}
        </View>
      </View>
    </>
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

const styles = StyleSheet.create({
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
});
