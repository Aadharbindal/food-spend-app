import {
  dearestMonth,
  dearestOrder,
  dishHabits,
  feeBands,
  longestBreak,
  monthRun,
  savingTip,
  spentBy,
} from './insights';

const NOW = new Date('2026-12-10T06:30:00Z');
const order = (id: string, day: string, grand_total: number, fee_total = 0) => ({
  id,
  ordered_at: `${day}T06:00:00Z`,
  grand_total,
  fee_total,
});

describe('monthRun', () => {
  const orders = [
    order('a', '2026-12-09', 30000),
    order('b', '2026-12-02', 20000),
    order('c', '2026-12-02', 10000),
    order('d', '2026-11-30', 40000),
    order('e', '2026-11-05', 25000),
  ];

  it('adds the running month up to today and says what it is heading for', () => {
    const run = monthRun(orders, NOW, '2026-12');
    expect(run.days).toBe(31);
    expect(run.spent).toEqual([0, 30000, 30000, 30000, 30000, 30000, 30000, 30000, 60000, 60000]);
    expect(run.before?.month).toBe('2026-11');
    expect(run.before?.spent).toHaveLength(30);
    expect(spentBy(run.before?.spent ?? [], 10)).toBe(25000);
    expect(run.heading).toBe(186000);
  });

  it('is whole for a month that is over, with nothing ahead and nothing before the first', () => {
    const run = monthRun(orders, NOW, '2026-11');
    expect([run.spent.length, run.spent.at(-1), run.heading, run.before]).toEqual([
      30,
      65000,
      null,
      null,
    ]);
  });

  it('does not guess from the first days, or from an order or two', () => {
    const early = new Date('2026-12-03T06:30:00Z');
    expect(monthRun(orders.slice(1), early, '2026-12').heading).toBeNull();
    expect(monthRun(orders.slice(1), NOW, '2026-12').heading).toBeNull();
  });

  it('takes the last day of a shorter month for a day it does not have', () => {
    expect(spentBy([1, 2, 3], 5)).toBe(3);
    expect(spentBy([], 1)).toBe(0);
  });
});

describe('feeBands', () => {
  const many = (total: number, fee: number, count = 3) =>
    Array.from({ length: count }, (_, index) =>
      order(`${total}-${index}`, '2026-12-01', total, fee),
    );

  it('gives the share of fees by the size of the order', () => {
    expect(feeBands([...many(20000, 4000), ...many(25000, 2500), ...many(50000, 2500)])).toEqual([
      { from: 0, to: 25000, times: 3, share: 0.2 },
      { from: 25000, to: 50000, times: 3, share: 0.1 },
      { from: 50000, to: null, times: 3, share: 0.05 },
    ]);
  });

  it('says nothing from one size, or from a few orders', () => {
    expect(feeBands([...many(20000, 4000), ...many(60000, 2500, 2)])).toEqual([]);
  });
});

describe('dishHabits', () => {
  const item = (order_id: string, raw_name: string, line_total: number) => ({
    order_id,
    raw_name,
    variant_raw: null,
    line_kind: 'item' as const,
    line_total,
    unit_price: line_total,
  });

  it('names what was ordered three times lately, with what one time less a month saves', () => {
    const orders = [
      ...['2026-12-01', '2026-11-20', '2026-11-01'].map((day, i) => order(`${i}`, day, 1)),
      order('old', '2026-01-01', 1),
    ];
    const items = [
      item('0', 'Biryani', 30000),
      item('1', 'biryani', 30000),
      item('2', 'Biryani', 33000),
      item('0', 'Naan', 5000),
      item('1', 'Naan', 5000),
      item('old', 'Naan', 5000),
    ];
    expect(dishHabits(orders, items, NOW)).toEqual([
      { key: 'biryani', name: 'Biryani', times: 3, yearlySaving: 372000 },
    ]);
  });
});

describe('the records', () => {
  it('finds the most days in a row without an order', () => {
    expect(
      longestBreak([
        order('a', '2026-12-09', 1),
        order('b', '2026-12-01', 1),
        order('c', '2026-11-30', 1),
      ]),
    ).toMatchObject({
      days: 7,
      after: order('b', '2026-12-01', 1).ordered_at,
      until: order('a', '2026-12-09', 1).ordered_at,
    });
    expect(longestBreak([order('a', '2026-12-09', 1)])).toBeNull();
    expect(longestBreak([order('a', '2026-12-09', 1), order('b', '2026-12-08', 1)])).toBeNull();
  });

  it('finds the month that cost most, once there are two to compare', () => {
    const now = new Date('2026-12-20T00:00:00Z');
    const december = [order('a', '2026-12-09', 5), order('b', '2026-12-08', 4)];
    expect(dearestMonth(december, now)).toBeNull();
    expect(dearestMonth([...december, order('c', '2026-10-07', 9)], now)).toEqual({
      month: '2026-12',
      total: 9,
    });
    expect(dearestMonth([...december, order('c', '2026-10-07', 10)], now)).toEqual({
      month: '2026-10',
      total: 10,
    });
  });

  it('finds the order that cost most, the first of equals', () => {
    const orders = [
      order('a', '2026-12-09', 5),
      order('b', '2026-12-08', 9),
      order('c', '2026-12-07', 9),
    ];
    expect(dearestOrder(orders)?.id).toBe('b');
    expect(dearestOrder([])).toBeNull();
  });
});

describe('savingTip', () => {
  /** A biryani for ₹313 on each of the last days, so many times. */
  const biryanis = (times: number) => {
    const orders = Array.from({ length: times }, (_, index) =>
      order(`b${index}`, `2026-11-${String(index + 10)}`, 40000),
    );
    const items = orders.map(({ id }) => ({
      order_id: id,
      raw_name: 'Chicken Biryani',
      variant_raw: null,
      line_kind: 'item' as const,
      line_total: 31300,
      unit_price: 31300,
    }));
    return savingTip(orders, items, NOW);
  };
  const dish = { key: 'chicken biryani', name: 'Chicken Biryani' };

  it('is about a week for a dish ordered nearly weekly', () => {
    // ₹313 in each of 52 weeks, over twelve months.
    expect(biryanis(12)).toEqual({ ...dish, less: 'week', saves: 135633, per: 'month' });
  });

  it('is about a month for a dish ordered less often', () => {
    expect(biryanis(11)).toEqual({ ...dish, less: 'month', saves: 375600, per: 'year' });
  });

  it('is none without a habit', () => {
    expect(biryanis(2)).toBeNull();
  });
});
