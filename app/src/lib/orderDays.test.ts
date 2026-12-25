import { busiestWeekday, heaviestDay, heavyDayAbove } from './orderDays';

const order = (ordered_at: string, grand_total: number) => ({ ordered_at, grand_total });
const NOW = new Date('2026-12-23T06:30:00Z');

describe('heavyDayAbove', () => {
  it('is one and a half times the usual order day of the last six months, in whole tens', () => {
    const orders = [
      // One day: ₹300 + ₹100.
      order('2026-12-18T06:00:00Z', 30000),
      order('2026-12-18T14:00:00Z', 10000),
      order('2026-11-02T14:00:00Z', 24500),
      // Too old to count.
      order('2026-05-01T14:00:00Z', 9000000),
    ];
    // (400 + 245) / 2 * 1.5 = 483.75
    expect(heavyDayAbove(orders, NOW)).toBe(49000);
  });

  it('never calls the only order heavy, and is 0 without orders', () => {
    expect(heavyDayAbove([order('2026-12-18T06:00:00Z', 30000)], NOW)).toBeGreaterThan(30000);
    expect(heavyDayAbove([order('2026-12-18T06:00:00Z', 500)], NOW)).toBeGreaterThanOrEqual(500);
    expect(heavyDayAbove([], NOW)).toBe(0);
    expect(heavyDayAbove([order('2026-12-18T06:00:00Z', 0)], NOW)).toBe(0);
  });
});

describe('heaviestDay', () => {
  it('names the day that cost most with its weekday', () => {
    const heat = [
      { day: 19, total: 100 },
      { day: 20, total: 96000 },
    ];
    expect(heaviestDay(heat, '2026-12')).toEqual({ total: 96000, name: 'Sunday 20' });
  });

  it('is null in a month without spending', () => {
    expect(heaviestDay([{ day: 1, total: 0 }], '2026-12')).toBeNull();
  });
});

describe('busiestWeekday', () => {
  it('is the weekday with most orders, by the date in India', () => {
    const orders = [
      // 1 Dec 2026 is a Tuesday; 20:00 UTC on Monday is already Tuesday in India.
      order('2026-11-30T20:00:00Z', 100),
      order('2026-12-08T10:00:00Z', 100),
      order('2026-12-09T10:00:00Z', 100),
    ];
    expect(busiestWeekday(orders)).toBe('Tuesdays');
  });

  it('claims no habit from single orders or a tie', () => {
    expect(busiestWeekday([])).toBeNull();
    expect(busiestWeekday([order('2026-12-08T10:00:00Z', 100)])).toBeNull();
    const tie = ['2026-12-01', '2026-12-08', '2026-12-02', '2026-12-09'];
    expect(busiestWeekday(tie.map((day) => order(`${day}T10:00:00Z`, 100)))).toBeNull();
  });
});
