/** What the picture of a month says. Pure. */
import {
  formatCount,
  formatMonthLong,
  parseInstant,
  parseMonth,
  toIndiaClock,
  writeRupees,
} from '@/lib/format';
import {
  allMonths,
  dishTotals,
  monthOf,
  type ItemRow,
  type OrderRow,
  type Summary,
} from '@/lib/summary';

type PosterOrder = OrderRow & { merchant_name: string | null };

export type MonthFacts = {
  /** `2026-12` */
  month: string;
  orders: number;
  places: number;
  /** Paise. */
  spent: number;
  /** The dish on the most orders; null when no dish is known. */
  dish: { name: string; times: number } | null;
};

const isIn =
  (month: string) =>
  ({ ordered_at }: Pick<OrderRow, 'ordered_at'>): boolean =>
    monthOf(parseInstant(ordered_at)) === month;

/** The months there is something to say about, the newest first. */
export function orderedMonths(orders: readonly OrderRow[], now: Date): Summary['months'] {
  return allMonths(orders, now).filter(({ month }) => orders.some(isIn(month)));
}

export function monthFacts(
  orders: readonly PosterOrder[],
  items: readonly ItemRow[],
  month: string,
): MonthFacts {
  const inMonth = orders.filter(isIn(month));
  // The costliest first, so that one wins among those ordered as often.
  const dishes = dishTotals(items, new Set(inMonth.map(({ id }) => id)));
  const most = Math.max(...dishes.map(({ count }) => count));
  const dish = dishes.find(({ count }) => count === most);
  return {
    month,
    orders: inMonth.length,
    places: new Set(inMonth.flatMap(({ merchant_name }) => merchant_name ?? [])).size,
    spent: inMonth.reduce((sum, { grand_total }) => sum + grand_total, 0),
    dish: dish === undefined ? null : { name: dish.name, times: dish.count },
  };
}

export type PosterText = {
  title: string;
  about: string;
  dish: string | null;
  times: string | null;
};

/** @param amounts whether the sum is on it: only when the user says so for this picture */
export function posterText(
  { month, orders, places, spent, dish }: MonthFacts,
  { amounts, now }: { amounts: boolean; now: Date },
): PosterText {
  const { year } = parseMonth(month);
  const thisYear = toIndiaClock(now.getTime()).getUTCFullYear() === year;
  const count = formatCount(orders, 'order');
  const from = places === 0 ? count : `${count} from ${formatCount(places, 'place')}`;
  return {
    title: thisYear ? formatMonthLong(month) : `${formatMonthLong(month)} ${year}`,
    about: amounts ? `${count}, ${writeRupees(spent)}` : from,
    dish: dish?.name ?? null,
    times: dish && (dish.times === 1 ? 'ordered once' : `ordered ${dish.times} times`),
  };
}
