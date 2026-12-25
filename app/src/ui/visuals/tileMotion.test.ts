import { landing, photoPop, settle, TILE_REST, tileScene } from './tileMotion';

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

  it('is still, level and without a passing sheen when nothing may move', () => {
    const one = tileScene(9, 2, W, false);
    expect(one).toEqual({ ...tileScene(9, 2, W, false), sheen: -1 });
    expect(one.box[1]).toBeCloseTo(W * 0.43, 0);
  });
});

describe('settle', () => {
  it('coasts after a flick, then comes back to rest', () => {
    let state = { turn: TILE_REST + 0.2, speed: 0.01 };
    const first = settle(state, 1, 0);
    expect(first.turn).toBeGreaterThan(state.turn);
    expect(first.speed).toBeLessThan(state.speed);
    for (let frame = 0; frame < 600; frame++) state = settle(state, 1, 0);
    expect(state.turn).toBeCloseTo(TILE_REST, 2);
  });

  it('returns the short way to the nearest whole turn', () => {
    let state = { turn: TILE_REST + 2.9, speed: 0 };
    for (let frame = 0; frame < 600; frame++) state = settle(state, 1, 0);
    expect(state.turn).toBeCloseTo(TILE_REST + 3, 2);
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
