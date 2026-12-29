/** How the slip over the plate moves: drawn across like a curtain, then in the air. Seconds. Pure. */
import { tokens } from '../tokens';

const { opens, leaves, air } = tokens.motion.curtain;

/**
 * How much of its width is drawn, `since` it began to be: a little past the whole on the way. With
 * `leaving` it has been pushed back for that long. The lower end comes `late` after the rail.
 */
export function drawnTo(since: number, leaving: number | null, late = 0): number {
  'worklet';
  if (leaving !== null) {
    const back = Math.min(1, Math.max(0, (leaving - late) / leaves));
    return 1 - back * back;
  }
  const way = Math.max(0, (since - late) / opens);
  return way >= 1 ? 1 : 1 - Math.exp(-5.2 * way) * Math.cos(5.6 * way);
}

/** A gust comes and goes every few seconds, 0 to 1. */
export function gustAt(seconds: number): number {
  'worklet';
  return Math.max(0, Math.sin(seconds * air.pace)) ** 3;
}

/** How strongly the air moves it: most as it has just been drawn, and never not at all. */
export function airAt(seconds: number, since: number): number {
  'worklet';
  const settling = air.drawn * Math.exp(-Math.max(0, since - air.holds) * air.settles);
  return Math.min(air.most, settling + air.gust * gustAt(seconds) + air.least);
}
