import {
  heatCell,
  leadingBlanks,
  moneyBarGeometry,
  orbitPoint,
  spendChartGeometry,
  type ChartBox,
} from './geometry';

const BOX: ChartBox = { width: 320, height: 132, padTop: 16, padBottom: 8 };

describe('spendChartGeometry', () => {
  it('chart path spans the full width and maps the max to the top padding', () => {
    const chart = spendChartGeometry([400, 900, 0, 300, 600, 450], 500, BOX);
    if (chart.kind !== 'path') throw new Error(`expected a path, got ${chart.kind}`);

    const xs = chart.points.map((point) => point.x);
    expect(xs[0]).toBe(0);
    expect(xs.at(-1)).toBe(BOX.width);
    // The largest month sits on the top padding, a zero month on the bottom padding.
    expect(chart.points[1]?.y).toBe(BOX.padTop);
    expect(chart.points[2]?.y).toBe(BOX.height - BOX.padBottom);
    // The line starts at the left edge and ends on the last point; the area closes along the
    // bottom of the box.
    expect(chart.line.startsWith('M0 ')).toBe(true);
    expect(chart.line.endsWith(`${BOX.width} ${chart.last.y}`)).toBe(true);
    expect(chart.area.endsWith(`L${BOX.width} ${BOX.height} L0 ${BOX.height} Z`)).toBe(true);
    expect(chart.last).toEqual(chart.points.at(-1));
    // The average is drawn on the same scale.
    expect(chart.averageY).toBeCloseTo(BOX.padTop + (1 - 500 / 900) * (132 - 16 - 8));
  });

  it('never draws the line above the top padding between two points (no overshoot)', () => {
    const chart = spendChartGeometry([0, 900, 0], null, BOX);
    if (chart.kind !== 'path') throw new Error('expected a path');
    const ys = [...chart.line.matchAll(/-?\d+(\.\d+)?/g)]
      .map((match) => Number(match[0]))
      .filter((_, index) => index % 2 === 1);
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(BOX.padTop);
    expect(chart.averageY).toBeNull();
  });

  it('scales to an average above every month so its line stays inside the box', () => {
    const chart = spendChartGeometry([100, 200], 400, BOX);
    if (chart.kind !== 'path') throw new Error('expected a path');
    expect(chart.averageY).toBe(BOX.padTop);
  });

  it('a single month draws a point, not a path', () => {
    const chart = spendChartGeometry([4200], 4200, BOX);
    expect(chart.kind).toBe('point');
    if (chart.kind !== 'point') return;
    expect(chart.point).toEqual({ x: BOX.width / 2, y: BOX.padTop });
    expect(chart.averageY).toBe(BOX.padTop);
  });

  it('draws months that are all zero flat on the bottom padding', () => {
    const chart = spendChartGeometry([0, 0, 0], null, BOX);
    if (chart.kind !== 'path') throw new Error('expected a path');
    expect(chart.points.every((point) => point.y === BOX.height - BOX.padBottom)).toBe(true);
  });

  it('has nothing to draw without months', () => {
    expect(spendChartGeometry([], null, BOX)).toEqual({ kind: 'empty' });
  });
});

describe('moneyBarGeometry', () => {
  it('money bar segments sum to 100% and discount is shown as a separate hatched segment', () => {
    // The approved Order mockup: food ₹437, fees ₹53.60, tax ₹35.40, discount ₹40.
    const bar = moneyBarGeometry({ food: 43700, fees: 5360, tax: 3540, discount: 4000 });

    expect(bar.segments.map((segment) => segment.key)).toEqual(['food', 'fees', 'tax']);
    const sum = bar.segments.reduce((total, segment) => total + segment.share, 0);
    expect(sum).toBeCloseTo(1, 10);
    expect(bar.segments[0]?.share).toBeCloseTo(43700 / 52600);
    // The discount is not one of the segments: it is laid over the end of the bar, hatched.
    expect(bar.discount).toEqual({ share: 4000 / 52600, hatched: true });
  });

  it('has no discount overlay when nothing was taken off', () => {
    expect(moneyBarGeometry({ food: 100, fees: 0, tax: 0, discount: 0 }).discount).toBeNull();
  });

  it('caps the discount at the whole bar and reads negative parts as zero', () => {
    const bar = moneyBarGeometry({ food: 1000, fees: -50, tax: 0, discount: 5000 });
    expect(bar.segments.map((segment) => segment.share)).toEqual([1, 0, 0]);
    expect(bar.discount?.share).toBe(1);
  });

  it('draws an empty bar for an order with nothing in it', () => {
    const bar = moneyBarGeometry({ food: 0, fees: 0, tax: 0, discount: 0 });
    expect(bar.segments.every((segment) => segment.share === 0)).toBe(true);
    expect(bar.discount).toBeNull();
  });
});

describe('heatCell', () => {
  it('heat colour is red above heavyAbove and emerald below, alpha grows with spend', () => {
    const heavyAbove = 60000;
    const monthMax = 96000;

    expect(heatCell(0, heavyAbove, monthMax)).toBeNull();

    const light = heatCell(18400, heavyAbove, monthMax);
    const medium = heatCell(45000, heavyAbove, monthMax);
    const exactlyHeavy = heatCell(60000, heavyAbove, monthMax);
    const heavy = heatCell(64000, heavyAbove, monthMax);
    const heaviest = heatCell(96000, heavyAbove, monthMax);

    expect([light, medium, exactlyHeavy].map((cell) => cell?.tone)).toEqual([
      'emerald',
      'emerald',
      'emerald',
    ]);
    expect([heavy, heaviest].map((cell) => cell?.tone)).toEqual(['red', 'red']);

    expect(medium!.opacity).toBeGreaterThan(light!.opacity);
    expect(heaviest!.opacity).toBeGreaterThan(heavy!.opacity);
    expect(heaviest!.opacity).toBeLessThanOrEqual(1);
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

describe('orbitPoint', () => {
  it('places a chip on an ellipse, starting at the top', () => {
    const top = orbitPoint(0, 0, 4, 100, 150);
    expect(top.x).toBeCloseTo(0);
    expect(top.y).toBeCloseTo(-150);
    const right = orbitPoint(0, 1, 4, 100, 150);
    expect(right.x).toBeCloseTo(100);
    expect(right.y).toBeCloseTo(0);
    // A quarter turn moves the first chip to where the second was.
    const turned = orbitPoint(Math.PI / 2, 0, 4, 100, 150);
    expect(turned.x).toBeCloseTo(100);
    expect(turned.y).toBeCloseTo(0);
  });
});
