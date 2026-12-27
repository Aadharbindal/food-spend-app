import type { MonthRun } from '@/lib/insights';

import { bandName, describeRun, runUntil } from './insightsText';

const run = (more: Partial<MonthRun> = {}): MonthRun => ({
  month: '2026-12',
  days: 31,
  spent: [10000, 30000],
  before: { month: '2026-11', spent: [20000, 20000, 90000] },
  heading: null,
  ...more,
});

describe('a month', () => {
  it('is named by the day, or as a whole once it is over', () => {
    expect(runUntil(run({ days: 2 }), 2)).toBe('All of December');
    expect(runUntil(run({ days: 2 }), 1)).toBe('By 1 December');
  });

  it('is told to screen readers with where the month is heading', () => {
    expect(describeRun(run({ heading: 465050 }))).toBe(
      'By 2 December: ₹300. ₹100 more than at this point in November. Heading for about ₹4,651.',
    );
  });
});

it('names the sizes of orders', () => {
  const band = { times: 3, share: 0 };
  expect(bandName({ ...band, from: 0, to: 25000 })).toBe('Under ₹250');
  expect(bandName({ ...band, from: 25000, to: 50000 })).toBe('₹250 to ₹500');
  expect(bandName({ ...band, from: 50000, to: null })).toBe('₹500 and more');
});
