/** What the page of one dish says. Money is integer paise; months are those in India. */
import { parseInstant } from './format';
import { recentStart } from './habits';
import { dishKey, dishName, isDishLine, monthOf, mostFrequent } from './summary';
import type { ItemRow, OrderRow } from './summary';

type PlacedOrder = Pick<OrderRow, 'id' | 'ordered_at'> & { merchant_name: string | null };

export type DishPlace = { name: string | null; total: number; times: number };

export type DishStats = {
  name: string;
  total: number;
  /** Orders with the dish, however many plates each had. */
  times: number;
  /** When it was ordered first and last (ISO, as the orders have it). */
  first: string;
  last: string;
  /** Where it came from, the place with the most spent on it first. */
  places: DishPlace[];
  /**
   * What a plate cost in each month it was ordered, oldest first, at most the last six of them: the
   * newest price of that month, of the variant ordered most, so that a half plate is no price cut.
   */
  prices: { month: string; price: number }[];
  /** That variant, when the invoice names one. */
  variant: string | null;
  /** What one time less a month saves in a year; null for a dish not ordered often lately. */
  yearlySaving: number | null;
};

const PRICES_SHOWN = 6;
/** From this many orders in the last 90 days on, a dish is a habit. */
const HABIT_FROM = 3;
const MONTHS_A_YEAR = 12;

/** What having a dish one time less a month saves in a year; null while it is no habit. */
export function habitSaving(recent: { total: number; times: number }): number | null {
  if (recent.times < HABIT_FROM) return null;
  return Math.round((recent.total * MONTHS_A_YEAR) / recent.times);
}

/** Everything about the dish with this `dishKey`; null when no order has it. */
export function dishStats(
  orders: readonly PlacedOrder[],
  items: readonly ItemRow[],
  key: string,
  now: Date,
): DishStats | null {
  const lines = items.filter((item) => isDishLine(item) && dishKey(item.raw_name) === key);
  const lineTotals = new Map<string, number>();
  for (const { order_id, line_total } of lines) {
    lineTotals.set(order_id, (lineTotals.get(order_id) ?? 0) + line_total);
  }
  const withDish = orders
    .filter(({ id }) => lineTotals.has(id))
    .map((order) => ({
      ...order,
      at: parseInstant(order.ordered_at),
      spent: lineTotals.get(order.id) ?? 0,
    }))
    .sort((a, b) => a.at - b.at);
  const [first] = withDish;
  const last = withDish.at(-1);
  if (first === undefined || last === undefined) return null;

  const recent = withDish.filter(({ at }) => at >= recentStart(now));
  const { prices, variant } = pricesOf(lines, withDish);
  return {
    name: dishName(lines.map(({ raw_name }) => raw_name)),
    total: sum(withDish),
    times: withDish.length,
    first: first.ordered_at,
    last: last.ordered_at,
    places: placesOf(withDish),
    prices,
    variant,
    yearlySaving: habitSaving({ total: sum(recent), times: recent.length }),
  };
}

const sum = (orders: readonly { spent: number }[]): number =>
  orders.reduce((total, { spent }) => total + spent, 0);

/** What was spent at each place, the most first. */
export function placesOf(
  orders: readonly { merchant_name: string | null; spent: number }[],
): DishPlace[] {
  const places = new Map<string | null, DishPlace>();
  for (const { merchant_name: name, spent } of orders) {
    const place = places.get(name) ?? { name, total: 0, times: 0 };
    places.set(name, { name, total: place.total + spent, times: place.times + 1 });
  }
  return [...places.values()].sort((a, b) => b.total - a.total || b.times - a.times);
}

function pricesOf(
  lines: readonly ItemRow[],
  orders: readonly { id: string; at: number }[],
): Pick<DishStats, 'prices' | 'variant'> {
  const counts = new Map<string, number>();
  for (const { variant_raw } of lines) {
    counts.set(variant_raw ?? '', (counts.get(variant_raw ?? '') ?? 0) + 1);
  }
  const variant = mostFrequent(counts);
  const priceIn = new Map(
    lines
      .filter(({ variant_raw }) => (variant_raw ?? '') === variant)
      .map(({ order_id, unit_price }) => [order_id, unit_price]),
  );
  // Oldest first, so the newest price of a month is the one that stays.
  const byMonth = new Map<string, number>();
  for (const { id, at } of orders) {
    const price = priceIn.get(id);
    if (price !== undefined) byMonth.set(monthOf(at), price);
  }
  return {
    prices: [...byMonth].map(([month, price]) => ({ month, price })).slice(-PRICES_SHOWN),
    variant: variant === '' ? null : variant,
  };
}
