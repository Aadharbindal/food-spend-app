import { slipsOf } from './slips';

const NOW = new Date('2026-12-23T06:30:00Z');
let id = 0;
/** An order at noon in India. */
const order = (day: string, rupees = 100) => ({
  id: `order-${(id += 1)}`,
  ordered_at: `${day}T06:30:00+00:00`,
  grand_total: rupees * 100,
  fee_total: 0,
});
const titles = (orders: ReturnType<typeof order>[], budget: number | null = null) =>
  slipsOf(orders, NOW, budget).map(({ title }) => title);
const slip = (orders: ReturnType<typeof order>[], title: RegExp, budget: number | null = null) =>
  slipsOf(orders, NOW, budget).find((each) => title.test(each.title));

describe('slipsOf', () => {
  it('counts the days since the last order, against the longest break so far', () => {
    expect(slip([order('2026-12-01'), order('2026-12-19')], /without/)).toEqual({
      title: '3 days without ordering',
      detail: 'Your longest is 17',
    });
    expect(slip([order('2026-12-21')], /without/)).toEqual({
      title: '1 day without ordering',
      detail: 'Your longest yet',
    });
  });

  it('counts whole days in India, not hours', () => {
    // 23:30 on the 21st in India: the 22nd is the one day without.
    const late = { ...order('2026-12-21'), ordered_at: '2026-12-21T18:00:00+00:00' };
    expect(titles([late])[0]).toBe('1 day without ordering');
    // 00:30 on the 22nd in India.
    const early = { ...order('2026-12-21'), ordered_at: '2026-12-21T19:00:00+00:00' };
    expect(titles([early])[0]).toBe('You ordered yesterday');
  });

  it.each([
    ['2026-12-23', 'You ordered today'],
    ['2026-12-24', 'You ordered today'],
    ['2026-12-22', 'You ordered yesterday'],
  ])('always has something to say: after an order on %s, “%s”', (day, title) => {
    expect(slipsOf([order(day)], NOW, null)).toEqual([
      { title, detail: expect.stringMatching(/^A day without/) },
    ]);
  });

  it('compares the month with the one before at the same point', () => {
    const before = [order('2026-11-05', 700), order('2026-11-28', 900)];
    expect(slip([...before, order('2026-12-10', 279)], /November/)).toEqual({
      title: '₹421 less than November',
      detail: 'At this point in the month',
    });
    expect(slip([...before, order('2026-12-10', 1000)], /November/)?.title).toBe(
      '₹300 more than November',
    );
    expect(slip([...before, order('2026-12-10', 700)], /November/)).toBeUndefined();
  });

  it('says what each day may still cost, while some of the budget is left', () => {
    const orders = [order('2026-12-10', 100)];
    // The 23rd to the 31st: nine days.
    expect(slip(orders, /a day/, 100000)).toEqual({
      title: '₹100 a day',
      detail: 'Until 31 December, to stay in your budget',
    });
    expect(slip(orders, /a day$/, 5000)).toBeUndefined();
    expect(slip(orders, /a day$/)).toBeUndefined();
  });

  it('names the weekday with the most orders lately, not one of long ago', () => {
    const wednesdays = [order('2026-12-02'), order('2026-12-09'), order('2026-12-11')];
    const old = ['2026-01-05', '2026-01-12', '2026-01-19'].map((day) => order(day));
    expect(slip([...old, ...wednesdays], /is your day/)).toEqual({
      title: 'Wednesday is your day',
      detail: '2 of your last 3 orders',
    });
    expect(slip([order('2026-12-02'), order('2026-12-11')], /is your day/)).toBeUndefined();
  });
});
