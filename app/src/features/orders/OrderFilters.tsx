import { ScrollView, StyleSheet } from 'react-native';

import { writeMoney } from '@/lib/format';
import type { OrderSort } from '@/lib/orderSearch';
import { ALL_MONTHS, type Period } from '@/lib/summary';
import { Pill } from '@/ui/primitives/Pill';
import { tokens } from '@/ui/tokens';

import { periodName } from './homeText';

export const SORTS: Record<OrderSort, string> = {
  newest: 'Newest',
  oldest: 'Oldest',
  costliest: 'Most expensive',
};

export const ALL_CITIES = 'All cities';
export const ALL_APPS = 'All apps';

export type OrderFiltersProps = {
  period: Period;
  sort: string;
  /** Null for all; undefined while there is only one to choose. */
  city: string | null | undefined;
  /** The same. */
  app: string | null | undefined;
  /** Undefined while no order has a discount. */
  discounted: boolean | undefined;
  /** Undefined while no PDF is kept. */
  pdfKept: boolean | undefined;
  /** Undefined while there is no bill to check. */
  toCheck: boolean | undefined;
  /** Only orders over this amount; 0 for all. */
  over: number;
  onMonth: () => void;
  onSort: () => void;
  onCity: () => void;
  onApp: () => void;
  onDiscounted: () => void;
  onPdfKept: () => void;
  onToCheck: () => void;
  onOver: () => void;
};

/** Which orders, and in which order; the row runs off the edge of the screen. */
export function OrderFilters({
  period,
  sort,
  city,
  app,
  discounted,
  pdfKept,
  toCheck,
  over,
  onMonth,
  onSort,
  onCity,
  onApp,
  onDiscounted,
  onPdfKept,
  onToCheck,
  onOver,
}: OrderFiltersProps) {
  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      keyboardShouldPersistTaps="handled"
      style={styles.scroll}
      contentContainerStyle={styles.row}
    >
      <Pill
        opens
        label={periodName(period)}
        hint="pick a month"
        selected={period !== ALL_MONTHS}
        onPress={onMonth}
      />
      {app !== undefined && (
        <Pill
          opens
          label={app ?? ALL_APPS}
          hint="pick an app"
          selected={app !== null}
          onPress={onApp}
        />
      )}
      {city !== undefined && (
        <Pill
          opens
          label={city ?? ALL_CITIES}
          hint="pick a city"
          selected={city !== null}
          onPress={onCity}
        />
      )}
      <Pill
        opens
        label={over === 0 ? 'Any amount' : `Over ${writeMoney(over)}`}
        hint="show only the large orders"
        selected={over !== 0}
        onPress={onOver}
      />
      {discounted !== undefined && (
        <Pill label="With a discount" selected={discounted} onPress={onDiscounted} />
      )}
      {toCheck !== undefined && <Pill label="To check" selected={toCheck} onPress={onToCheck} />}
      {pdfKept !== undefined && <Pill label="PDF kept" selected={pdfKept} onPress={onPdfKept} />}
      <Pill opens label={sort} hint="change the order" onPress={onSort} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  scroll: { marginHorizontal: -tokens.space.screen },
  row: {
    gap: tokens.space.xs,
    paddingHorizontal: tokens.space.screen,
    // Room for the touch areas, which reach past the pills.
    paddingVertical: tokens.space.xxs,
  },
});
