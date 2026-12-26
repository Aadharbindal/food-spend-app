/**
 * The pure maths behind the charts: where the spend curve runs, how the money bar splits, how
 * high a calendar day stands. No React and no Skia here, so every rule is unit-tested on its own
 * (geometry.test.ts) and the components only draw the result.
 *
 * Money arrives as integer paise; the maths only ever turns it into shares and coordinates.
 */

import { parseMonth } from '@/lib/format';

export type Point = { x: number; y: number };

/**
 * The drawing area of the spend chart, in dp. The months run from `padX` to `width - padX`,
 * the values between `top` and `bottom`, and the fill under the curve ends at `base`.
 */
export type ChartBox = {
  width: number;
  height: number;
  padX: number;
  top: number;
  bottom: number;
  base: number;
};

export type ChartGeometry = {
  points: Point[];
  /** The curve's slope at each month: dp down per month. */
  slopes: number[];
  /** SVG path of the curve; empty for a single month, which is just a dot. */
  line: string;
  /** The curve closed along the base: the gradient fill under it. */
  area: string;
  averageY: number | null;
};

/** Room under the lowest value and over the highest, as shares of the range between them. */
const ROOM = { below: 0.53, above: 0.19 };
/** How round the curve is: 0 is straight lines to each month, 1 the full natural curve. */
const ROUNDNESS = 0.8;

/** Two decimals are plenty for dp and keep the path strings short and stable. */
function round(value: number): number {
  return Math.round(value * 100) / 100;
}

/**
 * The slope through a month: along its two neighbours, but level at a peak, a dip or the end of a
 * flat run, and never over 3 times the gentler side. Within that a cubic stays between its two
 * points (Fritsch and Carlson), so the line shows no spending that was not there.
 */
function slopeAt(points: readonly Point[], index: number): number {
  const [before, here, after] = [points[index - 1], points[index], points[index + 1]];
  if (!before || !here || !after) return 0;
  const arriving = here.y - before.y;
  const leaving = after.y - here.y;
  if (arriving * leaving <= 0) return 0;
  const steepest = 3 * Math.min(Math.abs(arriving), Math.abs(leaving));
  const natural = ((arriving + leaving) / 2) * ROUNDNESS;
  return Math.sign(natural) * Math.min(Math.abs(natural), steepest);
}

/**
 * The spend curve for month totals (oldest first) and the average, on one scale. The scale covers
 * the range of the values rather than starting at zero, as approved, so that months can be told
 * apart; the amounts are always given as text next to it. Null when there are no months.
 */
export function spendChartGeometry(
  totals: readonly number[],
  average: number | null,
  box: ChartBox,
): ChartGeometry | null {
  if (totals.length === 0) return null;
  const values = average === null ? totals : [...totals, average];
  const lowest = Math.min(...values);
  const range = Math.max(...values) - lowest;
  const span = range * (1 + ROOM.below + ROOM.above);
  const y = (value: number) => {
    const share = range === 0 ? 0.5 : (value - lowest + range * ROOM.below) / span;
    return round(box.bottom - share * (box.bottom - box.top));
  };
  const averageY = average === null ? null : y(average);

  const last = totals.length - 1;
  const step = last === 0 ? 0 : (box.width - box.padX * 2) / last;
  const points = totals.map((total, index) => ({
    x: last === 0 ? box.width / 2 : round(box.padX + index * step),
    y: y(total),
  }));
  return { ...smoothLine(points, box.base), averageY };
}

type SmoothLine = Pick<ChartGeometry, 'points' | 'slopes' | 'line' | 'area'>;

/** The curve through evenly spaced points, and the same closed along the base. */
function smoothLine(points: Point[], base: number): SmoothLine {
  const slopes = points.map((_, index) => slopeAt(points, index));
  const first = points[0];
  const end = points.at(-1);
  if (first === undefined || end === undefined || points.length === 1) {
    return { points, slopes, line: '', area: '' };
  }
  let line = `M${first.x} ${first.y}`;
  points.slice(1).forEach((point, index) => {
    const from = points[index] as Point;
    const third = (point.x - from.x) / 3;
    const leave = from.y + (slopes[index] as number) / 3;
    const arrive = point.y - (slopes[index + 1] as number) / 3;
    line +=
      ` C${round(from.x + third)} ${round(leave)}, ` +
      `${round(point.x - third)} ${round(arrive)}, ${point.x} ${point.y}`;
  });
  const area = `${line} L${end.x} ${base} L${first.x} ${base} Z`;
  return { points, slopes, line, area };
}

export type RunningGeometry = {
  now: SmoothLine;
  before: SmoothLine | null;
  /** From the last day so far to where the month is heading; empty when that is not known. */
  ahead: string;
};

/**
 * What a month has cost by each of its days, against the month before, on one scale from zero.
 * `days` is how many days the width stands for: those of the longer month.
 */
export function runningGeometry(
  { now, before, heading }: { now: number[]; before: number[] | null; heading: number | null },
  days: number,
  box: ChartBox,
): RunningGeometry {
  const most = Math.max(1, now.at(-1) ?? 0, before?.at(-1) ?? 0, heading ?? 0);
  const step = (box.width - box.padX * 2) / Math.max(1, days - 1);
  const place = (total: number, index: number): Point => ({
    x: round(box.padX + index * step),
    y: round(box.bottom - (total / most) * (box.bottom - box.top)),
  });
  const line = smoothLine(now.map(place), box.base);
  const from = line.points.at(-1);
  const to = heading === null ? null : place(heading, days - 1);
  return {
    now: line,
    before: before && smoothLine(before.map(place), box.base),
    ahead: from && to ? `M${from.x} ${from.y} L${to.x} ${to.y}` : '',
  };
}

/** What one plate can stand for (paise): 1, 2 or 5 and any zeros, from ₹10. */
function plateWorth(most: number, limit: number): number {
  for (let ten = 1000; ; ten *= 10) {
    for (const worth of [ten, ten * 2, ten * 5]) {
      if (Math.round(most / worth) <= limit) return worth;
    }
  }
}

/**
 * Month totals as stacks of plates, at most `limit` in one, each worth the same round amount. What
 * little was spent is still one plate.
 */
export function plateStacks(totals: readonly number[], limit: number) {
  const worth = plateWorth(Math.max(0, ...totals), limit);
  const counts = totals.map((total) => (total <= 0 ? 0 : Math.max(1, Math.round(total / worth))));
  return { worth, counts };
}

type Shares = { width: number; padX: number };

/** The middle of a month's share of the width (dp). */
export function shareX(index: number, count: number, { width, padX }: Shares): number {
  return round(padX + ((index + 0.5) * (width - padX * 2)) / Math.max(1, count));
}

/** The month whose share of the width a finger at `x` is on, also past the edges. */
export function shareAt(x: number, count: number, { width, padX }: Shares): number {
  const share = (x - padX) / (width - padX * 2);
  return Math.max(0, Math.min(count - 1, Math.floor(share * count)));
}

/** The curve's height at a place between months (1.5: halfway from the second to the third). */
export function curveY(
  { points, slopes }: Pick<ChartGeometry, 'points' | 'slopes'>,
  at: number,
): number {
  'worklet';
  const last = points.length - 1;
  const place = Math.max(0, Math.min(last, at));
  const index = Math.min(Math.floor(place), Math.max(0, last - 1));
  const from = points[index]?.y ?? 0;
  const to = points[index + 1]?.y ?? from;
  const u = place - index;
  const u2 = u * u;
  const u3 = u2 * u;
  return (
    (2 * u3 - 3 * u2 + 1) * from +
    (u3 - 2 * u2 + u) * (slopes[index] ?? 0) +
    (3 * u2 - 2 * u3) * to +
    (u3 - u2) * (slopes[index + 1] ?? 0)
  );
}

/** The month nearest to a finger at `x` (dp from the chart's left edge). */
export function nearestIndex(x: number, count: number, box: ChartBox): number {
  const share = (x - box.padX) / (box.width - box.padX * 2);
  return Math.max(0, Math.min(count - 1, Math.round(share * (count - 1))));
}

/** The parts of a bill, in paise. `food` is the item lines before the discount. */
export type MoneyParts = { food: number; fees: number; tax: number; discount: number };
export type MoneyPart = keyof MoneyParts;
export const MONEY_PARTS: readonly MoneyPart[] = ['food', 'fees', 'tax', 'discount'];

/** Where each part of the bar ends, 0 to 1, in the order of `MONEY_PARTS`. */
export type MoneyBarEnds = [food: number, fees: number, tax: number, discount: number];

/**
 * How the money bar splits (approved Order sample). The whole bar is the bill before the
 * discount. The discount takes its share at the right end; food, fees and tax fill the rest in
 * proportion. A negative part (a correction gone odd) counts as zero; an empty bill gives an
 * empty bar.
 */
export function moneyBarGeometry(parts: MoneyParts): MoneyBarEnds {
  const [food, fees, tax, discount] = MONEY_PARTS.map((part) => Math.max(0, parts[part])) as [
    number,
    number,
    number,
    number,
  ];
  const gross = food + fees + tax;
  if (gross === 0) return [0, 0, 0, 0];
  const paid = 1 - Math.min(1, discount / gross);
  return [(food / gross) * paid, ((food + fees) / gross) * paid, paid, 1];
}

/** The part of the bar at `share` of its length; null on an empty bar. */
export function partAt(ends: MoneyBarEnds, share: number): MoneyPart | null {
  const place = Math.max(0, Math.min(1, share));
  const index = ends.findIndex((end, part) => place <= end && end > (ends[part - 1] ?? 0));
  return MONEY_PARTS[index] ?? null;
}

/** How high a calendar day stands: 0 no orders, 1 to 3 more and more spent, 4 a heavy day. */
export type HeatLevel = 0 | 1 | 2 | 3 | 4;

/** A day is heavy when it spent more than `heavyAbove`; the others rise in thirds up to that. */
export function heatCell(total: number, heavyAbove: number): HeatLevel {
  if (total <= 0) return 0;
  if (total > heavyAbove) return 4;
  return Math.max(1, Math.ceil((total / heavyAbove) * 3)) as HeatLevel;
}

/** Empty cells before the 1st of a `YYYY-MM` month in a calendar whose weeks start on Monday. */
export function leadingBlanks(month: string): number {
  const { year, month: monthNumber } = parseMonth(month);
  const sundayFirst = new Date(Date.UTC(year, monthNumber - 1, 1)).getUTCDay();
  return (sundayFirst + 6) % 7;
}
