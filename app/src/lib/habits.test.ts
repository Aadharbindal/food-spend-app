import { orderPace, yearlySaving } from './habits';

const NOW = new Date('2026-12-23T06:30:00Z');
const DAY = 24 * 60 * 60 * 1000;
/** Orders of ₹500, one every `every` days, going back `count` of them. */
const orders = (count: number, every: number) =>
  Array.from({ length: count }, (_, index) => ({
    ordered_at: new Date(NOW.getTime() - index * every * DAY).toISOString(),
    grand_total: 50000,
  }));

describe('orderPace', () => {
  it('counts by the week, over the last 90 days', () => {
    expect(orderPace(orders(100, 2), NOW)).toEqual({ unit: 'week', times: 4, perOrder: 50000 });
  });

  it('counts by the month when that is less than twice a week', () => {
    expect(orderPace(orders(20, 7), NOW)).toEqual({ unit: 'month', times: 4, perOrder: 50000 });
  });

  it('takes a new user by four weeks, so three orders in three days are no habit of seven', () => {
    expect(orderPace(orders(3, 1), NOW)).toEqual({ unit: 'month', times: 3, perOrder: 50000 });
  });

  it('is null for hardly any orders, or only old ones', () => {
    expect(orderPace([], NOW)).toBeNull();
    expect(orderPace(orders(1, 1), NOW)).toBeNull();
    const old = [{ ordered_at: '2026-01-01T10:00:00Z', grand_total: 100 }];
    expect(orderPace(old, NOW)).toBeNull();
  });

  it('keeps the average order a whole number of paise', () => {
    const three = orders(3, 1).map((order, index) => ({ ...order, grand_total: 100 + index }));
    three[0] = { ...three[0]!, grand_total: 101 };
    expect(Number.isInteger(orderPace(three, NOW)?.perOrder)).toBe(true);
  });
});

describe('yearlySaving', () => {
  it('is the orders left out, times what one costs', () => {
    const weekly = { unit: 'week', times: 4, perOrder: 51300 } as const;
    expect(yearlySaving(weekly, 3)).toBe(2667600);
    expect(yearlySaving(weekly, 4)).toBe(0);
    expect(yearlySaving({ ...weekly, unit: 'month' }, 0)).toBe(4 * 51300 * 12);
  });
});
