import { searchOrders, type OrderFilter } from './orderSearch';
import { ALL_MONTHS, type ItemRow } from './summary';

const order = (
  id: string,
  ordered_at: string,
  grand_total: number,
  merchant_name: string | null,
  merchant_city: string | null = 'Jaipur',
  discount_total = 0,
) => ({
  id,
  ordered_at,
  grand_total,
  fee_total: 0,
  merchant_name,
  merchant_city,
  discount_total,
});
const line = (order_id: string, raw_name: string, line_total: number): ItemRow => ({
  order_id,
  raw_name,
  variant_raw: null,
  line_kind: 'item',
  unit_price: line_total,
  line_total,
});

const ORDERS = [
  order('d', '2026-12-20T10:00:00Z', 48600, 'Dum Pukht House', 'Jaipur', -4000),
  order('c', '2026-12-05T10:00:00Z', 90000, 'Biryani Blues'),
  order('b', '2026-11-05T10:00:00Z', 50000, 'Royal Handi', 'Udaipur'),
  order('a', '2026-10-05T10:00:00Z', 20000, null, null, -1500),
];
const ITEMS = [
  line('d', 'Chicken Biryani', 32000),
  line('d', 'Egg Biryani', 10000),
  line('c', 'Kebab', 80000),
  line('b', 'Hyderabadi  Biryani', 34000),
  line('a', 'Dosa', 18000),
];

const search = (filter: Partial<OrderFilter>) =>
  searchOrders(ORDERS, ITEMS, {
    text: '',
    period: ALL_MONTHS,
    city: null,
    discounted: false,
    over: 0,
    sort: 'newest',
    ...filter,
  });
const ids = (filter: Partial<OrderFilter>) => search(filter).found.map((row) => row.order.id);

describe('searchOrders', () => {
  it('gives every order without a filter', () => {
    expect(ids({})).toEqual(['d', 'c', 'b', 'a']);
    expect(search({})).toMatchObject({ total: 208600, saved: 5500, dishes: null });
  });

  it('finds dishes and restaurants by the words in them, and adds up only the dishes', () => {
    const { found, dishes } = search({ text: ' BIRYANI ' });
    expect(found.map(({ order: { id }, dish }) => [id, dish])).toEqual([
      ['d', { name: 'Chicken Biryani', total: 42000 }],
      ['c', null],
      ['b', { name: 'Hyderabadi  Biryani', total: 34000 }],
    ]);
    expect(dishes).toEqual({ total: 76000, times: 2 });
  });

  it('wants every word, and finds nothing where there is nothing', () => {
    expect(ids({ text: 'biryani hyder' })).toEqual(['b']);
    expect(ids({ text: 'royal' })).toEqual(['b']);
    expect(search({ text: 'sushi' })).toEqual({ found: [], total: 0, saved: 0, dishes: null });
  });

  it('keeps to a month and to orders over an amount', () => {
    expect(ids({ period: '2026-12' })).toEqual(['d', 'c']);
    expect(ids({ over: 50000 })).toEqual(['c']);
  });

  it('keeps to a city, and to orders with a discount', () => {
    expect(ids({ city: 'Jaipur' })).toEqual(['d', 'c']);
    expect(search({ discounted: true })).toMatchObject({ total: 68600, saved: 5500 });
    expect(ids({ discounted: true, city: 'Jaipur' })).toEqual(['d']);
  });

  it('puts the oldest or the costliest first, a found dish by its own cost', () => {
    expect(ids({ sort: 'oldest' })).toEqual(['a', 'b', 'c', 'd']);
    expect(ids({ sort: 'costliest' })).toEqual(['c', 'b', 'd', 'a']);
    expect(ids({ sort: 'costliest', text: 'biryani' })).toEqual(['c', 'd', 'b']);
  });
});
