import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { inRange } from '@/lib/amountRange';
import { BUDGET } from '@/lib/budget';
import { writeRupees } from '@/lib/format';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { SheetActions } from '@/ui/SheetActions';
import { tokens } from '@/ui/tokens';

import { AmountPicker } from './AmountPicker';

const { step } = BUDGET.slider;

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
    () => budget ?? (usual === null ? BUDGET.first : Math.round(usual / step) * step),
  );
  const [amount, setAmount] = useState<number | null>(first);
  const [failed, setFailed] = useState(false);
  const save = (next: number | null) => {
    setFailed(false);
    onSave(next).then(onClose, () => setFailed(true));
  };
  return (
    <View style={styles.form}>
      <View style={styles.head}>
        <SectionTitle>Monthly budget</SectionTitle>
        {usual !== null && (
          <Text variant="small" tone="muted" tabular>
            Usually {writeRupees(usual)}
          </Text>
        )}
      </View>
      <AmountPicker
        label="Monthly budget"
        range={BUDGET}
        first={first}
        about={(fits) => `About ${writeRupees(fits / DAYS)} a day`}
        per=" a month"
        onChange={setAmount}
      />
      {failed && <ProblemText>It couldn’t be saved on this phone. Try again.</ProblemText>}
      <SheetActions
        leave={
          budget === null
            ? { label: 'Not now', onPress: onClose }
            : { label: 'Remove', onPress: () => save(null) }
        }
        go={{ label: 'Save', disabled: !inRange(BUDGET, amount), onPress: () => save(amount) }}
      />
    </View>
  );
}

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
});
