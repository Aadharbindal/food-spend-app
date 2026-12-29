import type { CityTotal } from '@/lib/cities';
import { formatMoney } from '@/lib/format';

import { ALL_CITIES } from './OrderFilters';
import { PickList } from './PickList';

export type CityPickerProps = {
  cities: readonly CityTotal[];
  /** What every order cost, those of no known city too. */
  total: number;
  /** Null for all. */
  selected: string | null;
  onPick: (city: string | null) => void;
};

/** In a sheet: the cities of the restaurants, with what went to each. */
export function CityPicker({ cities, total, ...rest }: CityPickerProps) {
  const options = [
    { value: null, label: ALL_CITIES, amount: formatMoney(total) },
    ...cities.map(({ name, total: spent }) => ({
      value: name,
      label: name,
      amount: formatMoney(spent),
    })),
  ];
  return <PickList title="City" options={options} {...rest} />;
}
