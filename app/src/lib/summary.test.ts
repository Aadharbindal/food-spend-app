import { summarise, type ItemRow, type OrderRow } from './summary';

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
  return { order_id: orderId, raw_name: rawName, line_total: lineTotal, line_kind: lineKind };
}

describe('summarise', () => {
  it('summarises zero and one order without NaN', () => {
    const empty = summarise([], [], NOW);
    expect(empty.changeRatio).toBeNull();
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
    expect(empty).toMatchObject({ monthTotal: 0, lastMonthTotal: 0, feeTotal: 0, orderCount: 0 });
    expect(empty.topDishes).toEqual([]);

    const only = order('2026-12-18T15:42:00Z', 48650, 5400);
    const one = summarise([only], [item(only.id, 'Paneer Tikka', 32000)], NOW);
    // JSON.stringify turns NaN and Infinity into null: only the two nullable fields may be null.
    const { changeRatio, average, ...rest } = one;
    expect(JSON.stringify(rest)).not.toContain('null');
    expect(changeRatio).toBeNull();
    expect(average).toBe(48650);
    expect(one).toMatchObject({ monthTotal: 48650, feeTotal: 5400, orderCount: 1 });
    expect(one.topDishes).toEqual([{ name: 'Paneer Tikka', total: 32000, count: 1 }]);
  });

  it('changeRatio is null when last month is 0', () => {
    const summary = summarise([order('2026-12-02T10:00:00Z', 30000)], [], NOW);
    expect(summary.lastMonthTotal).toBe(0);
    expect(summary.changeRatio).toBeNull();
  });

  it('compares the month with the last one', () => {
    const summary = summarise(
      [order('2026-12-02T10:00:00Z', 30000), order('2026-11-20T10:00:00Z', 20000)],
      [],
      NOW,
    );
    expect(summary).toMatchObject({ monthTotal: 30000, lastMonthTotal: 20000, changeRatio: 0.5 });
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
      { name: 'Chicken Dum Biryani', total: 58000, count: 2 },
      { name: 'Raita', total: 4000, count: 1 },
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
      { name: 'F', total: 6500, count: 1 },
      { name: 'E', total: 5000, count: 1 },
      { name: 'D', total: 4000, count: 1 },
      { name: 'C', total: 3000, count: 1 },
      { name: 'B', total: 2000, count: 1 },
    ]);
  });

  it('breaks a tie in dish totals by name', () => {
    const first = order('2026-12-05T08:00:00Z', 2000);
    const summary = summarise(
      [first],
      [item(first.id, 'Naan', 1000), item(first.id, 'Dal', 1000)],
      NOW,
    );
    expect(summary.topDishes.map((dish) => dish.name)).toEqual(['Dal', 'Naan']);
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

  it("counts only this month's orders in the dishes, fees and order count", () => {
    const now = order('2026-12-05T08:00:00Z', 20000, 3000);
    const old = order('2026-11-05T08:00:00Z', 50000, 9000);
    const summary = summarise(
      [now, old],
      [item(now.id, 'Dosa', 15000), item(old.id, 'Pizza', 45000)],
      NOW,
    );
    expect(summary).toMatchObject({ feeTotal: 3000, orderCount: 1 });
    expect(summary.topDishes).toEqual([{ name: 'Dosa', total: 15000, count: 1 }]);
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
    expect(summary).toMatchObject({ monthTotal: 30000, lastMonthTotal: 0 });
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
