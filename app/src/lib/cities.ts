/** Which cities the money went to: those of the restaurants, never of the user. Pure. */
import { placesOf } from './dishStats';

type CityOrder = { merchant_city: string | null; grand_total: number };

/** What went to each city, the most first; `name` is null for the orders whose city is not known. */
export function cityTotals(orders: readonly CityOrder[]) {
  return placesOf(
    orders.map(({ merchant_city, grand_total }) => ({
      merchant_name: merchant_city,
      spent: grand_total,
    })),
  );
}

export type CityTotal = { name: string; total: number; times: number };

/** The cities somebody can choose from; with only one there is no choice, so none. */
export function knownCities(orders: readonly CityOrder[]): CityTotal[] {
  const known = cityTotals(orders).flatMap(({ name, ...city }) =>
    name === null ? [] : [{ name, ...city }],
  );
  return known.length < 2 ? [] : known;
}
