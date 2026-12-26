import { firstMonth, homeRows, monthChange } from './homeText';
import { listRow } from './testing/orderRows';

const months = (...totals: number[]) =>
  totals.map((total, index) => ({ month: `2026-0${index + 1}`, total }));

describe('monthChange', () => {
  it('says more in red, and less in emerald, "so far" only for the running month', () => {
    const three = months(10000, 25000, 5000);
    expect(monthChange(three, 1, null)).toEqual({ text: '₹150 more than January', tone: 'red' });
    expect(monthChange(three, 2, null)).toEqual({
      text: '₹200 less than February so far',
      tone: 'emerald',
    });
    expect(monthChange(months(20000, 5000, 1), 1, null).text).toBe('₹150 less than January');
  });

  it('compares with nothing where there is nothing', () => {
    expect(monthChange(months(1, 2), 0, '2025-03')).toEqual({
      text: 'Oldest month shown',
      tone: 'muted',
    });
    expect(monthChange(months(1, 2), 0, '2026-01').text).toBe('First month with orders');
    expect(monthChange(months(0, 0, 300), 2, '2026-03').text).toBe('First month with orders');
    expect(monthChange(months(0, 0), 1, null).text).toBe('Same as January');
  });

  it('is not the first month when there are older orders than the months shown', () => {
    expect(monthChange(months(0, 0, 30000), 2, '2025-03').text).toBe('₹300 more than February');
  });

  it('finds the first month by the date in India', () => {
    expect(firstMonth([])).toBeNull();
    const orders = [listRow(), listRow({ ordered_at: '2025-03-31T20:00:00Z' })];
    expect(firstMonth(orders)).toBe('2025-04');
  });
});

describe('homeRows', () => {
  it('puts a heading over each month, by the date in India', () => {
    const rows = homeRows([
      // 1 January in India, still December in UTC.
      listRow({ id: 'a', ordered_at: '2026-12-31T20:00:00Z' }),
      listRow({ id: 'b', ordered_at: '2026-12-30T10:00:00Z' }),
      listRow({ id: 'c', ordered_at: '2026-12-02T10:00:00Z' }),
    ]);
    expect(rows.map((row) => (row.type === 'month' ? row.title : row.key))).toEqual([
      'January 2027',
      'a',
      'December 2026',
      'b',
      'c',
    ]);
    expect(homeRows([])).toEqual([]);
  });
});
