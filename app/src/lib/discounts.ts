/** What discounts took off the orders. Pure; integer paise. */

type DiscountOrder = {
  merchant_name: string | null;
  grand_total: number;
  /** Zero or less, as it is printed. */
  discount_total: number;
};

/** What the discount took off the order. */
export const savedOn = ({ discount_total }: Pick<DiscountOrder, 'discount_total'>): number =>
  Math.max(0, -discount_total);

export type DiscountPlace = {
  name: string | null;
  saved: number;
  /** On so many of its `orders`. */
  times: number;
  orders: number;
};

export type Discounts = {
  saved: number;
  paid: number;
  times: number;
  /** Where something was taken off, the most first. */
  places: DiscountPlace[];
};

export function discountsOf(orders: readonly DiscountOrder[]): Discounts {
  const places = new Map<string | null, DiscountPlace>();
  for (const order of orders) {
    const { merchant_name: name } = order;
    const place = places.get(name) ?? { name, saved: 0, times: 0, orders: 0 };
    const saved = savedOn(order);
    places.set(name, {
      name,
      saved: place.saved + saved,
      times: place.times + (saved > 0 ? 1 : 0),
      orders: place.orders + 1,
    });
  }
  const discounted = [...places.values()].filter(({ saved }) => saved > 0);
  return {
    saved: discounted.reduce((sum, { saved }) => sum + saved, 0),
    paid: orders.reduce((sum, { grand_total }) => sum + grand_total, 0),
    times: discounted.reduce((sum, { times }) => sum + times, 0),
    places: discounted.sort((a, b) => b.saved - a.saved || b.times - a.times),
  };
}
