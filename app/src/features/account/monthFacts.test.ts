import type { ItemRow } from '@/lib/summary';

import { monthFacts, orderedMonths, posterText } from './monthFacts';

const order = (id: string, day: string, merchant_name: string | null, grand_total: number) => ({
  id,
  ordered_at: `${day}T11:10:00+00:00`,
  merchant_name,
  grand_total,
  fee_total: 0,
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
  order('a', '2026-12-20', 'Royal Handi', 48600),
  order('b', '2026-12-10', 'Dosa Corner', 20040),
  order('c', '2026-12-02', 'Royal Handi', 30000),
  order('d', '2026-10-05', null, 90000),
];
const ITEMS = [
  line('a', 'Chicken Biryani', 34000),
  line('c', 'chicken biryani', 25000),
  line('b', 'Lobster', 99000),
  line('d', 'Kebab', 80000),
];
const NOW = new Date('2026-12-23T06:30:00Z');

it('counts one month, and finds what was ordered most often, not what cost most', () => {
  expect(monthFacts(ORDERS, ITEMS, '2026-12')).toEqual({
    month: '2026-12',
    orders: 3,
    places: 2,
    spent: 98640,
    dish: { name: 'Chicken Biryani', times: 2 },
  });
});

it('knows no dish where there is none', () => {
  expect(monthFacts(ORDERS, [], '2026-12').dish).toBeNull();
});

it('offers the months with orders only, the newest first', () => {
  expect(orderedMonths(ORDERS, NOW).map(({ month }) => month)).toEqual(['2026-12', '2026-10']);
});

it('words them, with the amount only when asked', () => {
  const facts = monthFacts(ORDERS, ITEMS, '2026-12');
  expect(posterText(facts, { amounts: false, now: NOW })).toEqual({
    title: 'December',
    about: '3 orders from 2 places',
    dish: 'Chicken Biryani',
    times: 'ordered 2 times',
  });
  expect(posterText(facts, { amounts: true, now: NOW }).about).toBe('3 orders, ₹986');
  const old = monthFacts(ORDERS, ITEMS, '2026-10');
  expect(posterText(old, { amounts: false, now: new Date('2027-01-03T06:30:00Z') })).toEqual({
    title: 'October 2026',
    about: '1 order',
    dish: 'Kebab',
    times: 'ordered once',
  });
});
