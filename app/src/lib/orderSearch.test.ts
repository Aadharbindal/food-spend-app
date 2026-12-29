import { searchOrders, type OrderFilter, type SearchedOrder } from './orderSearch';
import { ALL_MONTHS, type ItemRow } from './summary';

const order = (
  id: string,
  ordered_at: string,
  grand_total: number,
  merchant_name: string | null,
  merchant_city: string | null = 'Jaipur',
  discount_total = 0,
  more: Partial<
    Pick<SearchedOrder, 'source_invoices' | 'corrected_at' | 'platform' | 'brand'>
  > = {},
) => ({
  id,
  ordered_at,
  grand_total,
  fee_total: 0,
  merchant_name,
  merchant_city,
  discount_total,
  platform: 'zomato',
  brand: null,
  source_invoices: [],
  corrected_at: null,
  ...more,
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

const ALL: OrderFilter = {
  text: '',
  period: ALL_MONTHS,
  city: null,
  app: null,
  discounted: false,
  pdfAt: null,
  toCheck: false,
  over: 0,
  sort: 'newest',
};
const search = (filter: Partial<OrderFilter>) => searchOrders(ORDERS, ITEMS, { ...ALL, ...filter });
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

  it('keeps to one app', () => {
    const toing = { platform: 'swiggy', brand: 'toing' };
    const orders = [
      order('t', '2026-12-20T10:00:00Z', 1, 'A', null, 0, toing),
      order('z', '2026-12-20T10:00:00Z', 1, 'A'),
    ];
    const found = (app: string) =>
      searchOrders(orders, [], { ...ALL, app }).found.map((row) => row.order.id);
    expect(found('Toing')).toEqual(['t']);
    expect(found('Zomato')).toEqual(['z']);
  });

  it('keeps to orders whose PDF can still be opened, and to bills to check', () => {
    const at = Date.parse('2026-12-28T06:30:00Z');
    const with_ = (id: string, held_until: string | null, status: string, corrected_at = null) =>
      order(id, '2026-12-20T10:00:00Z', 1, 'A', null, 0, {
        source_invoices: [{ held_until, status }],
        corrected_at,
      });
    const orders = [
      with_('kept', '2026-12-29T00:00:00Z', 'parsed'),
      with_('lapsed', '2026-12-28T00:00:00Z', 'needs_review'),
      with_('gone', null, 'parsed'),
      order('none', '2026-12-20T10:00:00Z', 1, 'A'),
    ];
    const found = (filter: Partial<OrderFilter>) =>
      searchOrders(orders, [], { ...ALL, ...filter }).found.map((row) => row.order.id);
    expect(found({ pdfAt: at })).toEqual(['kept']);
    expect(found({ toCheck: true })).toEqual(['lapsed']);
  });

  it('puts the oldest or the costliest first, a found dish by its own cost', () => {
    expect(ids({ sort: 'oldest' })).toEqual(['a', 'b', 'c', 'd']);
    expect(ids({ sort: 'costliest' })).toEqual(['c', 'b', 'd', 'a']);
    expect(ids({ sort: 'costliest', text: 'biryani' })).toEqual(['c', 'd', 'b']);
  });
});
