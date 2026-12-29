import type { OrderSort } from '@/lib/orderSearch';

import { SORTS } from './OrderFilters';
import { PickList } from './PickList';

const OPTIONS = (Object.keys(SORTS) as OrderSort[]).map((value) => ({
  value,
  label: SORTS[value],
}));

export type SortPickerProps = { selected: OrderSort; onPick: (sort: OrderSort) => void };

/** In a sheet: which orders come first. */
export function SortPicker(props: SortPickerProps) {
  return <PickList title="Show first" options={OPTIONS} {...props} />;
}
