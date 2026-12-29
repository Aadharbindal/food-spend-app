import { tokens } from '../tokens';
import { airAt, drawnTo, gustAt } from './curtainMotion';

const { opens, leaves, lag } = tokens.motion.curtain;

describe('the curtain', () => {
  it('is drawn from the side to the whole width, a little past it on the way', () => {
    expect(drawnTo(0, null)).toBe(0);
    expect(drawnTo(opens * 0.15, null)).toBeGreaterThan(0.3);
    expect(drawnTo(opens * 0.35, null)).toBeGreaterThan(1);
    expect(drawnTo(opens, null)).toBe(1);
    expect(drawnTo(60, null)).toBe(1);
  });

  it('is pushed back to the side, its lower end after the upper one', () => {
    expect(drawnTo(60, 0)).toBe(1);
    expect(drawnTo(60, leaves)).toBe(0);
    expect(drawnTo(60, leaves, lag)).toBeGreaterThan(0);
    expect(drawnTo(60, leaves + lag, lag)).toBe(0);
  });

  it('is never still: it settles after it opens, and a gust comes by', () => {
    expect(airAt(0, 0)).toBeGreaterThan(airAt(0, 5));
    expect(airAt(0, 60)).toBeGreaterThan(0);
    expect(gustAt(0)).toBe(0);
    expect(Math.max(...Array.from({ length: 120 }, (_, i) => gustAt(i / 10)))).toBeGreaterThan(0.9);
  });
});
