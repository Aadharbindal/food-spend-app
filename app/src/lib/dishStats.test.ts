import { dishStats } from './dishStats';
import type { ItemRow } from './summary';

const NOW = new Date('2026-12-23T06:30:00Z');

const order = (id: string, ordered_at: string, merchant_name: string | null = 'Royal Handi') => ({
  id,
  ordered_at,
  merchant_name,
});
const line = (order_id: string, unit_price: number, more: Partial<ItemRow> = {}): ItemRow => ({
  order_id,
  raw_name: 'Chicken Biryani',
  variant_raw: null,
  line_kind: 'item',
  unit_price,
  line_total: unit_price,
  ...more,
});
const KEY = 'chicken biryani';

describe('dishStats', () => {
  const orders = [
    order('d', '2026-12-20T10:00:00Z'),
    order('c', '2026-12-02T10:00:00Z', 'Dum Pukht House'),
    order('b', '2026-11-10T10:00:00Z', 'Dum Pukht House'),
    order('a', '2025-03-10T10:00:00Z', null),
  ];
  const items = [
    line('a', 20000),
    line('b', 30000, { raw_name: 'chicken  biryani' }),
    line('c', 32000, { line_total: 64000 }),
    line('d', 34000),
    line('d', 9000, { raw_name: 'Raita' }),
    line('d', 0, { line_kind: 'combo_component' }),
  ];

  it('adds up the dish over its orders, and says where it came from', () => {
    expect(dishStats(orders, items, KEY, NOW)).toMatchObject({
      name: 'Chicken Biryani',
      total: 148000,
      times: 4,
      first: '2025-03-10T10:00:00Z',
      last: '2026-12-20T10:00:00Z',
      places: [
        { name: 'Dum Pukht House', total: 94000, times: 2 },
        { name: 'Royal Handi', total: 34000, times: 1 },
        { name: null, total: 20000, times: 1 },
      ],
      variant: null,
    });
  });

  it('gives the newest price of a plate in each month, not what several plates cost', () => {
    expect(dishStats(orders, items, KEY, NOW)?.prices).toEqual([
      { month: '2025-03', price: 20000 },
      { month: '2026-11', price: 30000 },
      { month: '2026-12', price: 34000 },
    ]);
  });

  it('follows the price of the variant ordered most, so a half plate is no price cut', () => {
    const half = [
      line('a', 30000, { variant_raw: 'Full' }),
      line('b', 31000, { variant_raw: 'Full' }),
      line('d', 18000, { variant_raw: 'Half' }),
    ];
    expect(dishStats(orders, half, KEY, NOW)).toMatchObject({
      variant: 'Full',
      prices: [
        { month: '2025-03', price: 30000 },
        { month: '2026-11', price: 31000 },
      ],
    });
  });

  it('says what one time less a month saves, from the last 90 days only', () => {
    // (300 + 640 + 340) / 3 an order, 12 times.
    expect(dishStats(orders, items, KEY, NOW)?.yearlySaving).toBe(512000);
    expect(dishStats(orders.slice(1), items, KEY, NOW)?.yearlySaving).toBeNull();
  });

  it('is null for a dish of no order', () => {
    expect(dishStats(orders, items, 'pizza', NOW)).toBeNull();
    expect(dishStats([], items, KEY, NOW)).toBeNull();
  });
});
