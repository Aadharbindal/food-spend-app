/** Which cities the money went to: those of the restaurants, never of the user. Pure. */
import { choicesBy, type Choice } from './choices';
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

/** The cities somebody can choose from. */
export function knownCities(orders: readonly CityOrder[]): Choice[] {
  return choicesBy(orders, ({ merchant_city }) => merchant_city);
}
