import {
  curveY,
  heatCell,
  leadingBlanks,
  moneyBarGeometry,
  nearestIndex,
  partAt,
  plateStacks,
  runningGeometry,
  shareAt,
  shareX,
  spendChartGeometry,
  type ChartBox,
} from './geometry';

const BOX: ChartBox = { width: 360, height: 262, padX: 30, top: 40, bottom: 216, base: 232 };

function chartOf(totals: number[], average: number | null = null) {
  const chart = spendChartGeometry(totals, average, BOX);
  if (chart === null) throw new Error('expected a chart');
  return chart;
}

describe('spendChartGeometry', () => {
  it('spreads the months between the side margins, so the last dot is never cut off', () => {
    const { points } = chartOf([5320, 4980, 6240, 5710, 6090, 7184]);
    expect(points).toHaveLength(6);
    expect(points[0]?.x).toBe(BOX.padX);
    expect(points[5]?.x).toBe(BOX.width - BOX.padX);
    const steps = points.slice(1).map(({ x }, index) => x - (points[index]?.x ?? 0));
    expect(Math.max(...steps) - Math.min(...steps)).toBeLessThan(0.02);
  });

  it('draws more spending higher up, with room above the top month and below the lowest', () => {
    const { points } = chartOf([5320, 4980, 6240, 5710, 6090, 7184]);
    const ys = points.map(({ y }) => y);
    expect(Math.min(...ys)).toBe(ys[5]);
    expect(Math.max(...ys)).toBe(ys[1]);
    expect(Math.min(...ys)).toBeGreaterThan(BOX.top);
    expect(Math.max(...ys)).toBeLessThan(BOX.bottom);
  });

  it('keeps the average and every point of the curve inside the box', () => {
    for (const [totals, average] of [
      [[0, 900, 0, 900, 0], 100],
      [[100, 200], 5000],
      [[0, 0, 0], 0],
      [[700000, 1, 700000], null],
    ] as [number[], number | null][]) {
      const chart = chartOf(totals, average);
      const steps = Array.from({ length: 101 }, (_, i) => (i / 100) * (totals.length - 1));
      const ys = [...steps.map((at) => curveY(chart, at)), chart.averageY ?? BOX.top];
      expect(Math.min(...ys)).toBeGreaterThanOrEqual(0);
      expect(Math.max(...ys)).toBeLessThanOrEqual(BOX.base);
    }
  });

  it.each([
    ['flat, then a rise', [0, 0, 0, 0, 0, 205533]],
    ['a rise, then flat', [0, 205533, 205533, 205533]],
    ['a single peak', [0, 0, 205533, 0, 0]],
    ['a small step before a large one', [100, 110, 5000, 4900]],
  ])('never runs past the two months it is between: %s', (_, totals) => {
    const chart = chartOf(totals);
    const { points, line } = chart;
    points.slice(1).forEach((to, index) => {
      const from = points[index] ?? to;
      const [high, low] = [Math.min(from.y, to.y) - 0.01, Math.max(from.y, to.y) + 0.01];
      for (let share = 0; share <= 1; share += 0.02) {
        expect(curveY(chart, index + share)).toBeGreaterThanOrEqual(high);
        expect(curveY(chart, index + share)).toBeLessThanOrEqual(low);
      }
      // The drawn line: a cubic lies between its control points.
      const control =
        line
          .split(' C')
          [index + 1]?.match(/-?[\d.]+/g)
          ?.map(Number) ?? [];
      for (const y of [control[1], control[3]]) {
        expect(y).toBeGreaterThanOrEqual(high);
        expect(y).toBeLessThanOrEqual(low);
      }
    });
  });

  it('draws a line that starts on the first month and an area closed along the base', () => {
    const { points, line, area } = chartOf([100, 300, 200]);
    expect(line.startsWith(`M${points[0]?.x} ${points[0]?.y} C`)).toBe(true);
    expect(line.endsWith(`${points[2]?.x} ${points[2]?.y}`)).toBe(true);
    expect(area).toBe(`${line} L330 232 L30 232 Z`);
  });

  it('puts equal months level, a single month in the middle, and nothing for no months', () => {
    const level = chartOf([4200, 4200]).points;
    expect(level[0]?.y).toBe(level[1]?.y);
    const { points, line } = chartOf([4200], 4200);
    expect(points[0]?.x).toBe(BOX.width / 2);
    expect(line).toBe('');
    expect(spendChartGeometry([], null, BOX)).toBeNull();
  });
});

describe('scrubbing', () => {
  it('follows the curve between months and stays on it at the ends', () => {
    const chart = chartOf([100, 300, 200]);
    expect(curveY(chart, 1)).toBeCloseTo(chart.points[1]?.y ?? NaN);
    expect(curveY(chart, 0.5)).toBeLessThan(chart.points[0]?.y ?? NaN);
    expect(curveY(chart, 0.5)).toBeGreaterThan(chart.points[1]?.y ?? NaN);
    expect(curveY(chart, 7)).toBeCloseTo(chart.points[2]?.y ?? NaN);
    expect(curveY(chart, -1)).toBeCloseTo(chart.points[0]?.y ?? NaN);
  });

  it('picks the month nearest to the finger, even past the edges', () => {
    expect(nearestIndex(0, 6, BOX)).toBe(0);
    expect(nearestIndex(119, 6, BOX)).toBe(1);
    expect(nearestIndex(500, 6, BOX)).toBe(5);
    expect(nearestIndex(100, 1, BOX)).toBe(0);
  });
});

describe('moneyBarGeometry', () => {
  // The approved Order sample: food ₹437, fees ₹53.60, tax ₹35.40, discount ₹40.
  const parts = { food: 43700, fees: 5360, tax: 3540, discount: 4000 };

  it('gives the discount its own end of the bar and shares the rest by amount', () => {
    const [food, fees, tax, discount] = moneyBarGeometry(parts);
    expect(discount).toBe(1);
    expect(1 - tax).toBeCloseTo(4000 / 52600);
    expect(food / tax).toBeCloseTo(43700 / 52600);
    expect((fees - food) / tax).toBeCloseTo(5360 / 52600);
  });

  it('fills the bar with the bill when there was no discount', () => {
    expect(moneyBarGeometry({ food: 300, fees: 100, tax: 0, discount: 0 })).toEqual([
      0.75, 1, 1, 1,
    ]);
  });

  it('caps the discount at the whole bar, reads negative parts as zero and draws no empty bill', () => {
    expect(moneyBarGeometry({ food: 1000, fees: -50, tax: 0, discount: 5000 })).toEqual([
      0, 0, 0, 1,
    ]);
    expect(moneyBarGeometry({ food: 0, fees: 0, tax: 0, discount: 0 })).toEqual([0, 0, 0, 0]);
  });

  it('finds the part under a tap', () => {
    const ends = moneyBarGeometry(parts);
    expect(partAt(ends, 0.1)).toBe('food');
    expect(partAt(ends, 0.8)).toBe('fees');
    expect(partAt(ends, 0.9)).toBe('tax');
    expect(partAt(ends, 0.99)).toBe('discount');
    expect(partAt(ends, 1.2)).toBe('discount');
    expect(partAt(moneyBarGeometry({ food: 0, fees: 0, tax: 0, discount: 0 }), 0.5)).toBeNull();
    // An empty part takes no space, so it cannot be tapped.
    expect(partAt([0.75, 1, 1, 1], 1)).toBe('fees');
  });
});

describe('heatCell', () => {
  it('leaves days without orders flat and raises the others, higher for more', () => {
    expect(heatCell(0, 60000)).toBe(0);
    expect(heatCell(15000, 60000)).toBe(1);
    expect(heatCell(30000, 60000)).toBe(2);
    expect(heatCell(60000, 60000)).toBe(3);
    expect(heatCell(60001, 60000)).toBe(4);
  });

  it('counts every order day as heavy when the limit is nothing', () => {
    expect(heatCell(1, 0)).toBe(4);
  });
});

describe('leadingBlanks', () => {
  it('counts the days before the 1st in a week that starts on Monday', () => {
    expect(leadingBlanks('2026-12')).toBe(1); // 1 Dec 2026 is a Tuesday
    expect(leadingBlanks('2026-06')).toBe(0); // a Monday
    expect(leadingBlanks('2026-11')).toBe(6); // a Sunday
  });

  it('rejects anything but YYYY-MM', () => {
    expect(() => leadingBlanks('2026-13')).toThrow(RangeError);
    expect(() => leadingBlanks('Dec')).toThrow(RangeError);
  });
});

describe('the plates of the months', () => {
  it('are worth a round amount that keeps the highest stack in reach', () => {
    expect(plateStacks([1084900, 1391800, 249100], 14)).toEqual({
      worth: 100000,
      counts: [11, 14, 2],
    });
    expect(plateStacks([1500000, 750000], 14)).toEqual({ worth: 200000, counts: [8, 4] });
    expect(plateStacks([60000], 14).worth).toBe(5000);
  });

  it('are one for a little, and none for nothing', () => {
    expect(plateStacks([100, 1000000, 0], 14).counts).toEqual([1, 10, 0]);
    expect(plateStacks([], 14)).toEqual({ worth: 1000, counts: [] });
  });

  it('stand in equal shares of the width, found under a finger also past the edges', () => {
    const across = { width: 324, padX: 12 };
    expect([0, 1, 2].map((index) => shareX(index, 3, across))).toEqual([62, 162, 262]);
    expect([0, 111, 113, 400].map((x) => shareAt(x, 3, across))).toEqual([0, 0, 1, 2]);
  });
});

describe('runningGeometry', () => {
  it('puts both months on one scale from zero, and leads on to where it is heading', () => {
    const running = runningGeometry({ now: [0, 100], before: [100, 200], heading: 400 }, 4, BOX);
    expect(running.now.points).toEqual([
      { x: 30, y: 216 },
      { x: 130, y: 172 },
    ]);
    expect(running.before?.points[1]?.y).toBe(128);
    expect(running.ahead).toBe('M130 172 L330 40');
  });

  it('leads nowhere when that is not known, and draws no line on the first day', () => {
    const running = runningGeometry({ now: [0], before: null, heading: null }, 31, BOX);
    expect([running.now.line, running.before, running.ahead]).toEqual(['', null, '']);
  });
});
