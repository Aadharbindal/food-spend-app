import { tokens } from '../tokens';
import {
  landing,
  moveTile,
  photoPop,
  SHONE,
  TILE_REST,
  tileScene,
  type TileInput,
  type TileState,
} from './tileMotion';

const W = 360;

describe('the landing', () => {
  it('spins one full turn and stops at the resting angle', () => {
    expect(landing(0)).toBeCloseTo(TILE_REST - 1);
    expect(landing(0.4)).toBeGreaterThan(landing(0.2));
    expect(landing(1.7)).toBeCloseTo(TILE_REST);
    expect(landing(60)).toBeCloseTo(TILE_REST);
  });

  it('falls from above, fades in and rings the water once it touches down', () => {
    const start = tileScene(0, 0, W, true);
    const down = tileScene(9, 9, W, true);
    expect(start.box[1]).toBeLessThan(down.box[1] as number);
    expect(start.al).toBe(0);
    expect(down.al).toBe(1);
    // Before the touch the ring's clock is far past its end, so no ring shows.
    expect(tileScene(0.1, 0.1, W, true).land).toBeGreaterThan(5);
    expect(tileScene(0.35, 0.35, W, true).land).toBeCloseTo(0.05);
  });

  it('lets the first shine cross the whole tile, gliding in and out', () => {
    const { first, takes } = tokens.motion.tile.sheen;
    const at = (share: number) => {
      const seconds = (first + takes * share) / 1000;
      return tileScene(seconds, seconds, W, true).sheen;
    };
    expect(at(-0.1)).toBeLessThan(0);
    expect(at(0.5)).toBeCloseTo(0.5);
    expect(at(0.05)).toBeLessThan(0.02);
    expect(at(0.95)).toBeGreaterThan(0.98);
    expect(at(1)).toBeCloseTo(1);
    expect(SHONE * 1000).toBeGreaterThanOrEqual(first + takes);
  });

  it('is still, level and without a passing sheen when nothing may move', () => {
    const one = tileScene(9, 2, W, false);
    expect(one).toEqual({ ...tileScene(9, 2, W, false), sheen: -1 });
    expect(one.box[1]).toBeCloseTo(W * 0.43, 0);
  });
});

describe('moveTile', () => {
  const resting: TileState = { turn: TILE_REST, speed: 0, now: 10, drag: 0, pulled: 0 };
  /** Runs the clock for a number of 1/60 s frames. */
  function wait(state: TileState, frames: number, input: Partial<TileInput> = {}): TileState {
    let next = state;
    for (let frame = 0; frame < frames; frame++) {
      const now = next.now + 1 / 60;
      next = moveTile(next, { now, drag: next.drag, held: false, since: 9, spins: true, ...input });
    }
    return next;
  }
  /** A drag of `steps` moves of `by` dp, its reports and the clock's taking turns. */
  function pull(state: TileState, steps: number, by: number): TileState {
    let next = state;
    for (let step = 0; step < steps; step++) {
      const drag = next.drag + by;
      next = moveTile(next, { now: next.now, drag, held: true, since: 9, spins: true });
      next = wait(next, 1, { held: true });
    }
    return next;
  }

  it('follows the finger at once, against the way the film runs', () => {
    const touched = { now: 10, drag: 52, held: true, since: 9, spins: true };
    expect(moveTile(resting, touched).turn).toBeCloseTo(TILE_REST - 0.1);
  });

  it('coasts after a flick, then comes back to rest', () => {
    const released = pull(resting, 6, 20);
    expect(released.speed).toBeLessThan(-0.03);
    const after = wait(released, 5);
    expect(after.turn).toBeLessThan(released.turn - 0.1);
    expect(Math.abs(after.speed)).toBeLessThan(Math.abs(released.speed));
    const { turn } = wait(after, 900);
    const away = turn - TILE_REST;
    expect(Math.abs(away - Math.round(away))).toBeLessThan(0.05);
  });

  it('does not fly off when the finger stops before letting go', () => {
    const stopped = wait(pull(resting, 6, 20), 20, { held: true });
    expect(Math.abs(stopped.speed)).toBeLessThan(0.001);
  });

  it('spins while landing, or lands facing the viewer when it has no frames', () => {
    const early = { now: 10.2, drag: 0, held: false, since: 0.2 };
    expect(moveTile(resting, { ...early, spins: true }).turn).toBeCloseTo(landing(0.2));
    expect(moveTile(resting, { ...early, spins: false }).turn).toBeCloseTo(TILE_REST, 1);
  });
});

describe('photoPop', () => {
  it('brings the photos in one after another, ending upright at full size', () => {
    expect(photoPop(0.8, 0).opacity).toBeGreaterThan(photoPop(0.8, 1).opacity);
    expect(photoPop(0.5, 0)).toMatchObject({ opacity: 0, scale: 0.7 });
    const end = photoPop(9, 1);
    expect(end.opacity).toBe(1);
    expect(end.scale).toBeCloseTo(1);
    expect(end.lift).toBeCloseTo(0);
    expect(photoPop(9, 0).tilt).toBeCloseTo(-5);
    expect(photoPop(9, 2).tilt).toBeCloseTo(5);
  });
});
