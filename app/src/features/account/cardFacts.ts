/** What the back of the card says: everything since the first order. Pure. */
import { dishTotals, type ItemRow } from '@/lib/summary';

type CardOrder = { id: string; merchant_name: string | null; grand_total: number };

/** Each is undefined until it is known. */
export type CardFacts = {
  /** Paise. */
  spent?: number;
  orders?: number;
  places?: number;
  dishes?: number;
};

export function cardFacts(
  orders: readonly CardOrder[] | undefined,
  items: readonly ItemRow[] | undefined,
): CardFacts {
  if (orders === undefined) return {};
  const facts: CardFacts = {
    spent: orders.reduce((sum, { grand_total }) => sum + grand_total, 0),
    orders: orders.length,
    places: new Set(orders.flatMap(({ merchant_name }) => merchant_name ?? [])).size,
  };
  if (items === undefined) return facts;
  return { ...facts, dishes: dishTotals(items, new Set(orders.map(({ id }) => id))).length };
}
