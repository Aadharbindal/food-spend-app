import type { Choice } from '@/lib/choices';
import { formatMoney } from '@/lib/format';

import { PickList } from './PickList';

export type ChoicePickerProps = {
  title: string;
  /** What choosing none of them is called. */
  all: string;
  choices: readonly Choice[];
  /** What every order cost, those that fit no choice too. */
  total: number;
  /** Null for all. */
  selected: string | null;
  onPick: (name: string | null) => void;
};

/** In a sheet: the cities or the apps, with what went to each. */
export function ChoicePicker({ title, all, choices, total, ...rest }: ChoicePickerProps) {
  const options = [
    { value: null, label: all, amount: formatMoney(total) },
    ...choices.map(({ name, total: spent }) => ({
      value: name,
      label: name,
      amount: formatMoney(spent),
    })),
  ];
  return <PickList title={title} options={options} {...rest} />;
}
