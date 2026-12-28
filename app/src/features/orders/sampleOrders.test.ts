import { dishCategory } from '@/lib/dishes';
import { summarise } from '@/lib/summary';

import { sampleReads } from './sampleOrders';

/** Just past midnight in India on the first of a month: the hardest moment for "in the past". */
const NOW = new Date('2026-12-31T18:35:00Z');

describe('the sample orders', () => {
  const orders = sampleReads.orders(NOW);

  it('fill six months, the newest first, none of them still to come', () => {
    const times = orders.map(({ ordered_at }) => Date.parse(ordered_at));
    expect(times).toEqual([...times].sort((a, b) => b - a));
    expect(times[0]).toBeLessThan(NOW.getTime());
    const { months } = summarise(orders, [], NOW, '2026-12');
    expect(months.filter(({ total }) => total === 0).map(({ month }) => month)).toEqual([
      '2027-01',
    ]);
  });

  it('add up, line by line', () => {
    for (const { id, grand_total, fee_total } of orders) {
      const detail = sampleReads.order(id, NOW);
      const lines = [
        ...(detail?.items ?? []).map(({ line_total }) => line_total),
        ...(detail?.charges ?? []).map(({ amount }) => amount),
      ];
      expect(lines.reduce((sum, amount) => sum + amount, 0)).toBe(grand_total);
      const fees = sampleReads.feeCharges(NOW).filter(({ order_id }) => order_id === id);
      expect(fees.reduce((sum, { amount }) => sum + amount, 0)).toBe(fee_total);
    }
  });

  it('have a photo for every dish', () => {
    const names = new Set(sampleReads.dishItems(NOW).map(({ raw_name }) => raw_name));
    expect([...names].filter((name) => dishCategory(name) === null)).toEqual([]);
  });

  it('know no other order', () => {
    expect(sampleReads.order('something-else', NOW)).toBeNull();
  });
});
