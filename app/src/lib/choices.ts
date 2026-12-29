/** What a list of orders can be narrowed down to: a city, an app. Pure. */
import { placesOf } from './dishStats';

/** One of them, with what went to it. */
export type Choice = { name: string; total: number; times: number };

/** The orders' names by what went to each, the most first; with only one there is no choice. */
export function choicesBy<Order extends { grand_total: number }>(
  orders: readonly Order[],
  nameOf: (order: Order) => string | null,
): Choice[] {
  const named = orders.map((order) => ({
    merchant_name: nameOf(order),
    spent: order.grand_total,
  }));
  const known = placesOf(named).flatMap(({ name, ...choice }) =>
    name === null ? [] : [{ name, ...choice }],
  );
  return known.length < 2 ? [] : known;
}
