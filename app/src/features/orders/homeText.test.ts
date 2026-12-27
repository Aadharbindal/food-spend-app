import { ALL_MONTHS } from '@/lib/summary';

import { greeting, listRows, monthChange, periodName } from './homeText';
import { listRow } from './testing/orderRows';

/** The newest first, from March 2026 back. */
const months = (...totals: number[]) =>
  totals.map((total, index) => ({ month: `2026-0${totals.length - index}`, total }));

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

describe('monthChange', () => {
  it('says more in red, and less in emerald, "so far" only for the running month', () => {
    const three = months(5000, 25000, 10000);
    expect(monthChange(three, '2026-02')).toEqual({ text: '₹150 more than January', tone: 'red' });
    expect(monthChange(three, '2026-03')).toEqual({
      text: '₹200 less than February so far',
      tone: 'emerald',
    });
    expect(monthChange(months(1, 5000, 20000), '2026-02').text).toBe('₹150 less than January');
    expect(monthChange(months(300, 300), '2026-02').text).toBe('Same as January');
  });

  it('compares with nothing where there is nothing', () => {
    expect(monthChange(months(2, 1), '2026-01').text).toBe('First month with orders');
    expect(monthChange(months(2, 1), '2025-12').text).toBe('Before your first order');
  });

  it('says since when for all months together', () => {
    expect(monthChange(months(2, 1), ALL_MONTHS)).toEqual({
      text: 'Since January 2026',
      tone: 'muted',
    });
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
