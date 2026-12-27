import type { MonthRun } from '@/lib/insights';
import { ALL_MONTHS } from '@/lib/summary';

import { greeting, listRows, monthChange, periodName, runChange } from './homeText';
import { listRow } from './testing/orderRows';

describe('greeting', () => {
  it.each([
    ['04:59', 'Good evening'],
    ['05:00', 'Good morning'],
    ['12:00', 'Good afternoon'],
    ['17:00', 'Good evening'],
  ])('at %s in India is “%s”', (time, text) => {
    expect(greeting(Date.parse(`2026-12-23T${time}:00+05:30`))).toBe(text);
  });
});

describe('runChange', () => {
  const run = (more: Partial<MonthRun> = {}): MonthRun => ({
    month: '2026-12',
    days: 31,
    spent: [10000, 30000],
    before: { month: '2026-11', spent: [20000, 20000, 90000] },
    heading: null,
    ...more,
  });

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
    expect(runChange(run({ days: 2 }), 2).text).toBe('₹600 less than November');
  });

  it('is nothing in the first month', () => {
    expect(runChange(run({ before: null }), 2).tone).toBe('muted');
  });
});

describe('monthChange', () => {
  const NOW = new Date('2026-03-10T06:30:00Z');
  const spent = (day: string, grand_total: number) =>
    listRow({ id: day, ordered_at: `${day}T10:00:00Z`, grand_total });
  const ORDERS = [
    spent('2026-03-02', 5000),
    // After the 10th: not part of "this point" in February.
    spent('2026-02-20', 21000),
    spent('2026-02-04', 4000),
    spent('2026-01-31', 10000),
  ];
  const change = (period: string) => monthChange(ORDERS, NOW, period);

  it('holds the running month against the same days of the month before', () => {
    expect(change('2026-03')).toEqual({
      text: '₹10 more than at this point in February',
      tone: 'red',
    });
  });

  it('holds a month that is over against all of the month before', () => {
    expect(change('2026-02')).toEqual({ text: '₹150 more than January', tone: 'red' });
  });

  it('compares with nothing where there is nothing', () => {
    expect(change('2026-01').text).toBe('Your first month with orders');
    expect(change('2025-12').text).toBe('Before your first order');
  });

  it('says since when for all months together', () => {
    expect(change(ALL_MONTHS)).toEqual({ text: 'Since January 2026', tone: 'muted' });
  });
});

it('names a period', () => {
  expect(periodName('2026-12')).toBe('December');
  expect(periodName(ALL_MONTHS)).toBe('All months');
});

describe('listRows', () => {
  const found = [
    // 1 January in India, still December in UTC.
    listRow({ id: 'a', ordered_at: '2026-12-31T20:00:00Z' }),
    listRow({ id: 'b', ordered_at: '2026-12-30T10:00:00Z' }),
    listRow({ id: 'c', ordered_at: '2026-12-02T10:00:00Z' }),
  ].map((order) => ({ order, dish: null }));
  const shown = (byMonth: boolean) =>
    listRows(found, { byMonth }).map((row) => (row.type === 'month' ? row.title : row.key));

  it('puts a heading over each month, by the date in India', () => {
    expect(shown(true)).toEqual(['January 2027', 'a', 'December 2026', 'b', 'c']);
    expect(listRows([], { byMonth: true })).toEqual([]);
  });

  it('leaves the headings out where the order is not by date', () => {
    expect(shown(false)).toEqual(['a', 'b', 'c']);
  });
});
