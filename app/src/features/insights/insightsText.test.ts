import type { MonthRun } from '@/lib/insights';

import { bandName, describeRun, runChange, runUntil } from './insightsText';

const run = (more: Partial<MonthRun> = {}): MonthRun => ({
  month: '2026-12',
  days: 31,
  spent: [10000, 30000],
  before: { month: '2026-11', spent: [20000, 20000, 90000] },
  heading: null,
  ...more,
});

describe('what a month is compared with', () => {
  it('is the month before at the same point', () => {
    expect(runChange(run(), 2)).toEqual({
      text: '₹100 more than at this point in November',
      tone: 'red',
    });
    expect(runChange(run(), 1)).toEqual({
      text: '₹100 less than at this point in November',
      tone: 'emerald',
    });
    expect(runChange(run({ spent: [20000] }), 1).text).toBe(
      'The same as at this point in November',
    );
  });

  it('is all of the month before once it is over', () => {
    const over = run({ days: 2 });
    expect(runChange(over, 2).text).toBe('₹600 less than November');
    expect(runUntil(over, 2)).toBe('All of December');
    expect(runUntil(over, 1)).toBe('By 1 December');
  });

  it('is nothing in the first month', () => {
    expect(runChange(run({ before: null }), 2).tone).toBe('muted');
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
