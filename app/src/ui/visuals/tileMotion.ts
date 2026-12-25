/**
 * How the upload-done tile moves (spec 5.2): it falls, spins once, rings the water, then sways;
 * a flick spins it and it settles back. Pure functions of time, ported from the approved sample
 * (docs/design/m3/render3d/sample2.src.html, "Upload done"). Turns are whole turns of the tile.
 */
import { tokens } from '../tokens';

const { tile } = tokens.motion;

/** The turn at which the tile faces the viewer best. */
export const TILE_REST = 5.2 / 72;
/** How far the resting tile sways to each side (turns). */
const SWAY = 2.4 / 72;
/** Per 1/60 s: the speed a flick keeps, the pull back to rest, and the speed that counts as none. */
const COAST = 0.93;
const PULL = 0.045;
const SLOW = 0.06 / 72;
/** The tile's height and size over the water, as shares of the stage's width. */
const PLACE = { y: 0.43, drop: 0.34, half: 0.37, bob: 0.008 };
/** Seconds after the start: the touch, and how long the ring is worth drawing. */
const TOUCH = 0.3;
const RING_OVER = 9;

/** A springy 0 to 1 that shoots a little past and settles. */
function bounce(x: number): number {
  'worklet';
  return x <= 0 ? 0 : 1 - Math.exp(-6.2 * x) * Math.cos(9 * x);
}

/** The tile's turn while landing, `seconds` after it started. */
export function landing(seconds: number): number {
  'worklet';
  const left = 1 - Math.min(1, (seconds * 1000) / tile.spin);
  return TILE_REST - left ** 4;
}

export type TileTurn = { turn: number; speed: number };

/** One step of the resting tile, `frames` sixtieths of a second long, at clock time `now` (s). */
export function settle({ turn, speed }: TileTurn, frames: number, now: number): TileTurn {
  'worklet';
  const slower = speed * COAST ** frames;
  const coasted = turn + speed * frames;
  if (Math.abs(slower) >= SLOW) return { turn: coasted, speed: slower };
  const away = coasted - TILE_REST;
  const nearest = away - Math.round(away);
  const target = Math.sin(now / 1.7) * SWAY;
  return { turn: coasted + (target - nearest) * Math.min(1, PULL * frames), speed: slower };
}

/** The water shader's moving uniforms, `since` seconds after the landing began. */
export function tileScene(since: number, now: number, width: number, moving: boolean) {
  'worklet';
  const drop = PLACE.drop * (1 - bounce(since * 0.9));
  const bob = moving ? Math.sin(now / 0.9) * PLACE.bob : 0;
  return {
    box: [width / 2, width * (PLACE.y - drop - bob), width * PLACE.half],
    t: now,
    land: since < TOUCH ? RING_OVER : since - TOUCH,
    al: Math.min(1, since / 0.62),
    sheen: moving ? ((since - 1.1) % 5.5) / 1.3 : -1,
  };
}

/** Where dish photo `index` is, `since` seconds after the landing began. */
export function photoPop(since: number, index: number) {
  'worklet';
  const { first, between } = tile.photos;
  const shown = bounce(since - (first + index * between) / 1000);
  return {
    opacity: Math.min(1, Math.max(0, shown * 1.6)),
    lift: (1 - shown) * 46,
    tilt: (index - 1) * 5 * shown,
    scale: 0.7 + 0.3 * shown,
  };
}
