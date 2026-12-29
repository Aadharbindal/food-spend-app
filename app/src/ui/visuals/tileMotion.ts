/**
 * How the upload-done tile moves (spec 5.2): it falls, spins once, rings the water, then sways;
 * a flick spins it and it settles back. Pure functions of time, ported from the approved sample
 * (docs/design/m3/render3d/sample2.src.html, "Upload done"). Turns are whole turns of the tile.
 */
import { tokens } from '../tokens';

const { tile } = tokens.motion;

/** The turn at which the tile faces the viewer best. */
export const TILE_REST = 5.2 / 72;
/** The tile's height and size over the water, as shares of the stage's width. */
const PLACE = { y: 0.43, drop: 0.34, half: 0.37 };
/** Long enough (s) after the touch that its ring has died away. */
const RING_OVER = 9;

/** Seconds after the landing began at which its shine has crossed the whole tile. */
export const SHONE = (tile.sheen.first + tile.sheen.takes) / 1000;

/** Where the shine is, 0 to 1: it glides in and out. Outside of that it is off the tile. */
function glide(x: number): number {
  'worklet';
  return x <= 0 || x >= 1 ? x : x * x * (3 - 2 * x);
}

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

export type TileState = {
  turn: number;
  /** Turns per 1/60 s. */
  speed: number;
  /** The clock (s) and the drag (dp) this state is for. */
  now: number;
  drag: number;
  /** How far the finger has turned the tile since the clock last moved on. */
  pulled: number;
};

export type TileInput = {
  now: number;
  drag: number;
  held: boolean;
  /** Seconds since the landing began. */
  since: number;
  /** Whether the landing spins; without its frames the tile lands facing the viewer. */
  spins: boolean;
};

/**
 * The tile's next state. The finger and the clock report separately, in any order: a drag turns
 * the tile at once, and its speed is worked out only when the clock moves on.
 */
export function moveTile(state: TileState, input: TileInput): TileState {
  'worklet';
  const { now, drag, held, since, spins } = input;
  if (spins && since * 1000 < tile.spin) {
    return { turn: landing(since), speed: 0, now, drag, pulled: 0 };
  }
  // The film turns the front to the left, so a drag to the right plays it back.
  const moved = (state.drag - drag) / tile.turnDrag;
  const pulled = state.pulled + moved;
  const turn = state.turn + moved;
  const frames = Math.max(0, now - state.now) * 60;
  if (frames === 0) return { turn, speed: state.speed, now, drag, pulled };

  const { grip, coast, pull, slow } = tile.flick;
  if (held) {
    // Eased, so one late report does not count as a stop, and a finger that rests does.
    const speed = state.speed + (pulled / frames - state.speed) * (1 - (1 - grip) ** frames);
    return { turn, speed, now, drag, pulled: 0 };
  }
  const speed = state.speed * coast ** frames;
  const next = { turn: turn + state.speed * frames, speed, now, drag, pulled: 0 };
  if (Math.abs(speed) >= slow) return next;
  const away = next.turn - TILE_REST;
  const nearest = away - Math.round(away);
  const target = Math.sin((now * 1000) / tile.sway.pace) * tile.sway.by;
  return { ...next, turn: next.turn + (target - nearest) * Math.min(1, pull * frames) };
}

/** The water shader's moving uniforms, `since` seconds after the landing began. */
export function tileScene(since: number, now: number, width: number, moving: boolean) {
  'worklet';
  const drop = PLACE.drop * (1 - bounce(since * 0.9));
  const { fade, touch, bob, sheen } = tile;
  const float = moving ? Math.sin((now * 1000) / bob.pace) * bob.by : 0;
  const ms = since * 1000;
  return {
    box: [width / 2, width * (PLACE.y - drop - float), width * PLACE.half],
    t: now,
    land: ms < touch ? RING_OVER : (ms - touch) / 1000,
    al: Math.min(1, ms / fade),
    sheen: moving ? glide(((ms - sheen.first) % sheen.every) / sheen.takes) : -1,
  };
}

/** Where dish photo `index` is, `since` seconds after the landing began. */
export function photoPop(since: number, index: number) {
  'worklet';
  const { first, between, rise, from, lean } = tile.photos;
  const shown = bounce(since - (first + index * between) / 1000);
  return {
    opacity: Math.min(1, Math.max(0, shown * 1.6)),
    lift: (1 - shown) * rise,
    tilt: (index - 1) * lean * shown,
    scale: from + (1 - from) * shown,
  };
}
