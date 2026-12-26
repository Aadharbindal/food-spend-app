import {
  ALL_MONTHS,
  allMonths,
  summarise,
  summaryWindowStart,
  type ItemRow,
  type OrderRow,
} from './summary';

// 23 Dec 2026, 12:00 in India: the current month is December 2026 (31 days).
const NOW = new Date('2026-12-23T06:30:00Z');

let nextId = 0;
function order(orderedAt: string, grandTotal: number, feeTotal = 0): OrderRow {
  nextId += 1;
  return {
    id: `order-${nextId}`,
    ordered_at: orderedAt,
    grand_total: grandTotal,
    fee_total: feeTotal,
  };
}

function item(
  orderId: string,
  rawName: string,
  lineTotal: number,
  lineKind: ItemRow['line_kind'] = 'item',
): ItemRow {
  return {
    order_id: orderId,
    raw_name: rawName,
    variant_raw: null,
    unit_price: lineTotal,
    line_total: lineTotal,
    line_kind: lineKind,
  };
}

describe('summarise', () => {
  it('summarises zero and one order without NaN', () => {
    const empty = summarise([], [], NOW);
    expect(empty.average).toBeNull();
    expect(empty.months).toEqual([
      { month: '2026-07', total: 0 },
      { month: '2026-08', total: 0 },
      { month: '2026-09', total: 0 },
      { month: '2026-10', total: 0 },
      { month: '2026-11', total: 0 },
      { month: '2026-12', total: 0 },
    ]);
    expect(empty.heat).toHaveLength(31);
    expect(empty.heat.every((cell) => cell.total === 0)).toBe(true);
    expect(empty).toMatchObject({ total: 0, feeTotal: 0, orderCount: 0 });
    expect(empty.topDishes).toEqual([]);

    const only = order('2026-12-18T15:42:00Z', 48650, 5400);
    const one = summarise([only], [item(only.id, 'Paneer Tikka', 32000)], NOW);
    // JSON.stringify turns NaN and Infinity into null: only the average may be null.
    const { average, ...rest } = one;
    expect(JSON.stringify(rest)).not.toContain('null');
    expect(average).toBe(48650);
    expect(one).toMatchObject({ total: 48650, feeTotal: 5400, orderCount: 1 });
    expect(one.topDishes).toEqual([
      { key: 'paneer tikka', name: 'Paneer Tikka', total: 32000, count: 1 },
    ]);
  });

  it("groups 'Chicken Dum Biryani' and 'chicken  dum biryani' as one dish", () => {
    const first = order('2026-12-05T08:00:00Z', 40000);
    const second = order('2026-12-12T08:00:00Z', 35000);
    const summary = summarise(
      [first, second],
      [
        item(first.id, 'Chicken Dum Biryani', 30000),
        item(second.id, ' chicken  dum biryani ', 28000),
        item(second.id, 'Raita', 4000),
      ],
      NOW,
    );
    expect(summary.topDishes).toEqual([
      { key: 'chicken dum biryani', name: 'Chicken Dum Biryani', total: 58000, count: 2 },
      { key: 'raita', name: 'Raita', total: 4000, count: 1 },
    ]);
  });

  it('counts a dish once per order, and keeps the top five by total', () => {
    const first = order('2026-12-05T08:00:00Z', 90000);
    const names = ['A', 'B', 'C', 'D', 'E', 'F'];
    const items = names.map((name, index) => item(first.id, name, (index + 1) * 1000));
    // The same dish twice in one order (two variants) is one order of it.
    items.push(item(first.id, 'f', 500));
    const summary = summarise([first], items, NOW);
    expect(summary.topDishes).toEqual([
      { key: 'f', name: 'F', total: 6500, count: 1 },
      { key: 'e', name: 'E', total: 5000, count: 1 },
      { key: 'd', name: 'D', total: 4000, count: 1 },
      { key: 'c', name: 'C', total: 3000, count: 1 },
      { key: 'b', name: 'B', total: 2000, count: 1 },
    ]);
  });

  it('breaks a tie in dish totals by name, by code point and not the device locale', () => {
    const first = order('2026-12-05T08:00:00Z', 2000);
    const summary = summarise(
      [first],
      [item(first.id, 'apple pie', 1000), item(first.id, 'Banana Split', 1000)],
      NOW,
    );
    // Code points put upper case first; a locale-aware compare would put 'apple pie' first.
    expect(summary.topDishes.map((dish) => dish.name)).toEqual(['Banana Split', 'apple pie']);
  });

  it('leaves combo components out of the dishes, as the parser leaves them out of the total', () => {
    const first = order('2026-12-05T08:00:00Z', 25000);
    const summary = summarise(
      [first],
      [
        item(first.id, 'Thali Combo', 25000),
        item(first.id, 'Dal Makhani', 0, 'combo_component'),
        item(first.id, 'Extra Butter', 2000, 'addon'),
      ],
      NOW,
    );
    expect(summary.topDishes.map((dish) => dish.name)).toEqual(['Thali Combo', 'Extra Butter']);
  });

  it('counts the dishes, fees and orders of the period: this month, another one, or all', () => {
    const current = order('2026-12-05T08:00:00Z', 20000, 3000);
    const earlier = order('2026-07-05T08:00:00Z', 50000, 9000);
    // 18:00Z on 30 Jun is 23:30 on 30 Jun in India: just before the window opens.
    const older = order('2026-06-30T18:00:00Z', 90000, 1000);
    const orders = [current, earlier, older];
    const items = [
      item(current.id, 'Dosa', 15000),
      item(earlier.id, 'Pizza', 45000),
      item(older.id, 'Thali', 80000),
    ];
    const dishes = (period?: string) =>
      summarise(orders, items, NOW, period).topDishes.map(({ name }) => name);
    expect(summarise(orders, items, NOW)).toMatchObject({ feeTotal: 3000, orderCount: 1 });
    expect(dishes()).toEqual(['Dosa']);
    expect(summarise(orders, items, NOW, '2026-07')).toMatchObject({
      total: 50000,
      feeTotal: 9000,
      orderCount: 1,
    });
    expect(dishes('2026-07')).toEqual(['Pizza']);
    const all = summarise(orders, items, NOW, ALL_MONTHS);
    expect(all).toMatchObject({ total: 160000, feeTotal: 13000, orderCount: 3, heat: [] });
    expect(all.months.at(-1)?.month).toBe('2026-12');
    expect(dishes(ALL_MONTHS)).toEqual(['Thali', 'Pizza', 'Dosa']);
  });

  it('keeps showing the last six months for one of them, and the six before for an older one', () => {
    const shown = (period: string) => summarise([], [], NOW, period).months.map((m) => m.month);
    expect(shown('2026-07')).toEqual(shown('2026-12'));
    expect(shown('2026-02')).toEqual([
      '2026-01',
      '2026-02',
      '2026-03',
      '2026-04',
      '2026-05',
      '2026-06',
    ]);
    // Picking one of those moves none of them.
    expect(shown('2026-06')).toEqual(shown('2026-02'));
    expect(shown('2026-01')).toEqual(shown('2026-02'));
    expect(shown('2025-12').at(-1)).toBe('2025-12');
    expect(summarise([], [], NOW, '2026-02').heat).toHaveLength(28);
  });

  it('shows a dish under its most frequent spelling, ties going to the first by code point', () => {
    const [a, b, c, d] = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04'].map((day) =>
      order(`${day}T08:00:00Z`, 1000),
    ) as [OrderRow, OrderRow, OrderRow, OrderRow];
    const lines = [
      item(a.id, 'chicken biryani', 100),
      item(b.id, 'Chicken Biryani', 100),
      item(c.id, 'Chicken  Biryani', 100),
      // 'dal' and 'Dal' once each: the tie goes to 'Dal' ('D' < 'd'), whatever the row order.
      item(d.id, 'dal', 50),
      item(d.id, 'Dal', 50),
    ];
    const names = (rows: ItemRow[]) =>
      summarise([a, b, c, d], rows, NOW).topDishes.map((dish) => dish.name);
    expect(names(lines)).toEqual(['Chicken Biryani', 'Dal']);
    expect(names([...lines].reverse())).toEqual(['Chicken Biryani', 'Dal']);
  });

  it('counts an order on its Asia/Kolkata day for the heatmap', () => {
    // 20:00Z on the 18th is 01:30 on the 19th in India.
    const summary = summarise(
      [order('2026-12-18T20:00:00Z', 30000), order('2026-12-19T10:00:00+05:30', 10000)],
      [],
      NOW,
    );
    expect(summary.heat.find((cell) => cell.day === 18)?.total).toBe(0);
    expect(summary.heat.find((cell) => cell.day === 19)?.total).toBe(40000);
    expect(summary.heat.map((cell) => cell.day)).toEqual(
      Array.from({ length: 31 }, (_, index) => index + 1),
    );
  });

  it('puts an order in its Asia/Kolkata month', () => {
    // 19:00Z on 30 Nov is 00:30 on 1 Dec in India.
    const summary = summarise([order('2026-11-30T19:00:00Z', 30000)], [], NOW);
    expect(summary).toMatchObject({ total: 30000 });
  });

  it('reads the current month in Asia/Kolkata too', () => {
    // 20:00Z on 30 Nov is already 1 Dec in India: the current month is December.
    const summary = summarise([], [], new Date('2026-11-30T20:00:00Z'));
    expect(summary.months.at(-1)?.month).toBe('2026-12');
    expect(summary.heat).toHaveLength(31);
  });

  it('zero-fills six months across a year end, oldest first, and ignores older orders', () => {
    const summary = summarise(
      [order('2026-03-10T08:00:00Z', 70000), order('2026-09-10T08:00:00Z', 12000)],
      [],
      new Date('2027-02-10T08:00:00Z'),
    );
    expect(summary.months).toEqual([
      { month: '2026-09', total: 12000 },
      { month: '2026-10', total: 0 },
      { month: '2026-11', total: 0 },
      { month: '2026-12', total: 0 },
      { month: '2027-01', total: 0 },
      { month: '2027-02', total: 0 },
    ]);
    // February 2027 has 28 days.
    expect(summary.heat).toHaveLength(28);
  });

  it('averages from the first month in the window with an order, rounded to a paisa', () => {
    // October, November and December count: (10001 + 0 + 20000) / 3 = 10000.33.
    const summary = summarise(
      [order('2026-10-10T08:00:00Z', 10001), order('2026-12-10T08:00:00Z', 20000)],
      [],
      NOW,
    );
    expect(summary.average).toBe(10000);
  });

  it('counts a month with only a zero-total order as a month with an order', () => {
    const summary = summarise(
      [order('2026-11-10T08:00:00Z', 0), order('2026-12-10T08:00:00Z', 30001)],
      [],
      NOW,
    );
    expect(summary.average).toBe(15001);
  });
});

describe('allMonths', () => {
  it('lists every month since the first order, the newest first, also the empty ones', () => {
    const orders = [
      order('2026-12-10T08:00:00Z', 20000),
      order('2026-10-10T08:00:00Z', 5000),
      // 1 October in India.
      order('2026-09-30T20:00:00Z', 1000),
    ];
    expect(allMonths(orders, NOW)).toEqual([
      { month: '2026-12', total: 20000 },
      { month: '2026-11', total: 0 },
      { month: '2026-10', total: 6000 },
    ]);
    expect(allMonths([order('2025-12-31T08:00:00Z', 1)], NOW)).toHaveLength(13);
    expect(allMonths([], NOW)).toEqual([{ month: '2026-12', total: 0 }]);
  });
});

describe('summaryWindowStart', () => {
  it('is midnight in India on the first day of the oldest of the six months', () => {
    expect(summaryWindowStart(NOW).toISOString()).toBe('2026-06-30T18:30:00.000Z');
    // Across a year end: February 2027 opens a window from September 2026.
    expect(summaryWindowStart(new Date('2027-02-10T08:00:00Z')).toISOString()).toBe(
      '2026-08-31T18:30:00.000Z',
    );
    // 20:00Z on 30 Nov is already December in India.
    expect(summaryWindowStart(new Date('2026-11-30T20:00:00Z')).toISOString()).toBe(
      '2026-06-30T18:30:00.000Z',
    );
  });
});
