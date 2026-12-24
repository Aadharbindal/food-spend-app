/**
 * The pure maths behind the visuals: where the spend line runs, how the money bar splits, what
 * colour a heatmap day gets, where the orbiting chips sit. No React and no Skia here, so every
 * rule is unit-tested on its own (geometry.test.ts) and the components only draw the result.
 *
 * Money arrives as integer paise; the maths only ever turns it into shares and coordinates.
 */

export type Point = { x: number; y: number };

/** The drawing area of the spend chart, in dp. Padding keeps the line and its dot inside. */
export type ChartBox = { width: number; height: number; padTop: number; padBottom: number };

export type ChartGeometry =
  | { kind: 'empty' }
  /** One month: a dot, since one value makes no line. */
  | { kind: 'point'; point: Point; averageY: number | null }
  | {
      kind: 'path';
      points: Point[];
      /** SVG path of the line, smooth and never above the highest point. */
      line: string;
      /** The line closed along the bottom of the box: the gradient fill under it. */
      area: string;
      last: Point;
      averageY: number | null;
    };

/** Two decimals are plenty for dp and keep the path strings short and stable. */
function round(value: number): number {
  return Math.round(value * 100) / 100;
}

/**
 * The spend line for month totals (oldest first) and the average line, on one shared scale: the
 * largest of the months and the average touches the top padding, zero touches the bottom
 * padding. The first month sits on the left edge and the last on the right edge.
 */
export function spendChartGeometry(
  totals: readonly number[],
  average: number | null,
  box: ChartBox,
): ChartGeometry {
  if (totals.length === 0) return { kind: 'empty' };

  const max = Math.max(...totals, average ?? 0);
  const bottom = box.height - box.padBottom;
  const span = bottom - box.padTop;
  const y = (value: number) => (max === 0 ? bottom : round(box.padTop + (1 - value / max) * span));
  const averageY = average === null ? null : y(average);

  if (totals.length === 1) {
    return { kind: 'point', point: { x: box.width / 2, y: y(totals[0] ?? 0) }, averageY };
  }

  const step = box.width / (totals.length - 1);
  const points = totals.map((total, index) => ({ x: round(index * step), y: y(total) }));
  const line = smoothLine(points);
  return {
    kind: 'path',
    points,
    line,
    area: `${line} L${box.width} ${box.height} L0 ${box.height} Z`,
    last: points[points.length - 1] as Point,
    averageY,
  };
}

/**
 * A smooth line through the points: each segment is a cubic Bézier whose control points sit
 * halfway along it at the heights of its two ends. Tangents are flat at every point, so the
 * curve never overshoots above a peak or below a trough.
 */
function smoothLine(points: readonly Point[]): string {
  const [first, ...rest] = points as [Point, ...Point[]];
  let previous = first;
  let path = `M${first.x} ${first.y}`;
  for (const point of rest) {
    const midX = round((previous.x + point.x) / 2);
    path += ` C${midX} ${previous.y}, ${midX} ${point.y}, ${point.x} ${point.y}`;
    previous = point;
  }
  return path;
}

/** The parts of a bill, in paise. `food` is the item lines before the discount. */
export type MoneyParts = { food: number; fees: number; tax: number; discount: number };

export type MoneyBarGeometry = {
  /** Food, fees and tax as shares of the bill before the discount: they sum to 1. */
  segments: { key: 'food' | 'fees' | 'tax'; share: number }[];
  /** The part the discount took off, laid hatched over the end of the bar; null when none. */
  discount: { share: number; hatched: true } | null;
};

/**
 * How the money bar splits (approved Order mockup): food, fees and tax fill the bar as shares of
 * the bill before the discount; the discount is not a fourth segment but a hatched overlay on the
 * right end, as wide as the share it took off. A negative part (a correction gone odd) counts as
 * zero; an empty bill gives an empty bar.
 */
export function moneyBarGeometry(parts: MoneyParts): MoneyBarGeometry {
  const food = Math.max(0, parts.food);
  const fees = Math.max(0, parts.fees);
  const tax = Math.max(0, parts.tax);
  const gross = food + fees + tax;
  const share = (amount: number) => (gross === 0 ? 0 : amount / gross);
  const discount = Math.max(0, parts.discount);
  return {
    segments: [
      { key: 'food', share: share(food) },
      { key: 'fees', share: share(fees) },
      { key: 'tax', share: share(tax) },
    ],
    discount:
      gross === 0 || discount === 0
        ? null
        : { share: Math.min(1, discount / gross), hatched: true },
  };
}

export type HeatTone = 'red' | 'emerald';

/** Fill opacity for a day: a floor so light days still show, growing with spend (v3 kit). */
const HEAT_OPACITY: Record<HeatTone, { floor: number; range: number }> = {
  emerald: { floor: 0.22, range: 0.62 },
  red: { floor: 0.45, range: 0.5 },
};

/**
 * A heatmap day's fill: none for a day without orders, red for a heavy day (spend strictly above
 * `heavyAbove`), emerald otherwise. Opacity grows with the day's share of the month's biggest day.
 */
export function heatCell(
  total: number,
  heavyAbove: number,
  monthMax: number,
): { tone: HeatTone; opacity: number } | null {
  if (total <= 0) return null;
  const tone: HeatTone = total > heavyAbove ? 'red' : 'emerald';
  const strength = Math.min(1, total / Math.max(monthMax, total));
  const { floor, range } = HEAT_OPACITY[tone];
  return { tone, opacity: round(floor + strength * range) };
}

const MONTH_KEY = /^(\d{4})-(0[1-9]|1[0-2])$/;

/** Empty cells before the 1st of a `YYYY-MM` month in a calendar whose weeks start on Monday. */
export function leadingBlanks(month: string): number {
  const match = MONTH_KEY.exec(month);
  if (!match) throw new RangeError(`leadingBlanks expects YYYY-MM: ${month}`);
  const sundayFirst = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, 1)).getUTCDay();
  return (sundayFirst + 6) % 7;
}

/**
 * Where chip `index` of `count` sits on an ellipse (radii `radiusX`, `radiusY`) once the orbit
 * has turned by `angle` radians: chip 0 starts at the top, the rest spread evenly clockwise.
 * Runs on the UI thread inside animated styles, hence the worklet directive.
 */
export function orbitPoint(
  angle: number,
  index: number,
  count: number,
  radiusX: number,
  radiusY: number,
): Point {
  'worklet';
  const theta = angle + (index / count) * 2 * Math.PI - Math.PI / 2;
  return { x: radiusX * Math.cos(theta), y: radiusY * Math.sin(theta) };
}
