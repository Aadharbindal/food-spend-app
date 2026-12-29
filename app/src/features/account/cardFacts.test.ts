import { cardFacts } from './cardFacts';

const order = (id: string, merchant_name: string | null, grand_total: number) => ({
  id,
  merchant_name,
  grand_total,
});
const line = (order_id: string, raw_name: string) => ({
  order_id,
  raw_name,
  variant_raw: null,
  line_kind: 'item' as const,
  line_total: 100,
  unit_price: 100,
});

it('counts what was spent, the orders, the restaurants and the dishes', () => {
  const orders = [order('a', 'Handi', 100), order('b', 'Handi', 250), order('c', null, 50)];
  const items = [line('a', 'Naan'), line('b', ' naan '), line('b', 'Dosa')];
  expect(cardFacts(orders, items)).toEqual({ spent: 400, orders: 3, places: 1, dishes: 2 });
});

it('does not know what has not been read', () => {
  expect(cardFacts(undefined, undefined)).toEqual({});
  expect(cardFacts([order('a', 'Handi', 100)], undefined).dishes).toBeUndefined();
});
