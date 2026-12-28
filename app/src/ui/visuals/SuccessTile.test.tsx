/** @jest-environment ./jest.skia-env.js */
import { act, render } from '@testing-library/react-native';
import type { ReactElement } from 'react';
import { makeMutable, type SharedValue } from 'react-native-reanimated';

import type { MotionPolicy } from '../motion/useMotionPolicy';
import { tokens } from '../tokens';
import { SuccessTile } from './SuccessTile';
import { landing, SHONE, TILE_REST } from './tileMotion';
import type { PackState } from './useFramePlayer';

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('../motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));
jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);

/** The clock, the finger and the frame player, all moved by the test. */
const mockPhone = {} as {
  seconds: SharedValue<number>;
  dragged: SharedValue<number>;
  held: SharedValue<boolean>;
  position: SharedValue<number>;
  pack: PackState;
};
jest.mock('../motion/useVisualClock', () => ({
  useVisualClock: () => ({ ref: null, seconds: mockPhone.seconds, running: true }),
}));
jest.mock('../motion/useHorizontalPan', () => ({
  useHorizontalDrag: () => ({ handlers: {}, dragged: mockPhone.dragged, held: mockPhone.held }),
}));
jest.mock('./useFramePlayer', () => ({
  useFramePlayer: (_source: unknown, position: SharedValue<number>) => {
    mockPhone.position = position;
    return {
      sheet: { value: null },
      last: { value: null },
      uniforms: { value: {} },
      pack: mockPhone.pack,
    };
  },
}));

const { spin, turnDrag, patience } = tokens.motion.tile;
const LANDED = spin / 1000 + 1;
const tile = (playKey = 1): ReactElement => <SuccessTile images={[]} playKey={playKey} />;

/** Lets Reanimated work out what follows from the values just set. */
const settled = (ms = 20) =>
  act(async () => void (await new Promise((done) => setTimeout(done, ms))));
async function tick(seconds: number) {
  mockPhone.seconds.set(mockPhone.seconds.get() + seconds);
  await settled();
}

beforeEach(() => {
  mockPhone.seconds = makeMutable(0);
  mockPhone.dragged = makeMutable(0);
  mockPhone.held = makeMutable(false);
  mockPhone.pack = 'ready';
});

describe('a flick', () => {
  /** Drags at a steady pace, the finger's and the clock's news arriving one after the other. */
  async function drag(steps: number, by: number) {
    mockPhone.held.set(true);
    for (let step = 0; step < steps; step++) {
      mockPhone.dragged.set(mockPhone.dragged.get() + by);
      await settled();
      await tick(1 / 60);
    }
  }

  it('keeps the tile spinning the way it was pushed, then lets it settle', async () => {
    await render(tile());
    await settled();
    await tick(LANDED);
    await drag(6, 20);
    const released = mockPhone.position.get();
    mockPhone.held.set(false);
    await settled();
    for (let frame = 0; frame < 5; frame++) await tick(1 / 60);
    // A drag to the right turns the film back, and it goes on by itself after the release.
    expect(mockPhone.position.get()).toBeLessThan(released - (20 / turnDrag) * 1.5);
    for (let second = 0; second < 40; second++) await tick(0.25);
    const away = mockPhone.position.get() - TILE_REST;
    expect(Math.abs(away - Math.round(away))).toBeLessThan(0.05);
  });
});

describe('the first landing', () => {
  const REST = TILE_REST - 1;

  it('waits in place for the frames, then spins from the start', async () => {
    mockPhone.pack = 'loading';
    const view = await render(tile());
    await tick(0.6);
    expect(mockPhone.position.get()).toBeCloseTo(REST);
    mockPhone.pack = 'ready';
    await view.rerender(tile());
    await tick(0.2);
    expect(mockPhone.position.get()).toBeCloseTo(landing(0.2));
  });

  it.each([
    ['never come', 'loading', patience + 50],
    ['cannot be read', 'failed', 0],
  ] as const)(
    'lands facing the viewer, without a spin, when the frames %s',
    async (_, pack, wait) => {
      mockPhone.pack = pack;
      const view = await render(tile());
      await settled(wait);
      await tick(0.2);
      // Coming after all, they must not make the tile jump into a spin.
      mockPhone.pack = 'ready';
      await view.rerender(tile());
      await tick(0.2);
      const away = mockPhone.position.get() - TILE_REST;
      expect(Math.abs(away - Math.round(away))).toBeLessThan(0.05);
    },
  );

  it('says once when its shine has crossed the tile, counted from the landing', async () => {
    const onShone = jest.fn();
    const shining = () => <SuccessTile images={[]} playKey="once" onShone={onShone} />;
    mockPhone.pack = 'loading';
    const view = await render(shining());
    await tick(1); // Waiting for the frames is not a part of it.
    mockPhone.pack = 'ready';
    await view.rerender(shining());
    await tick(SHONE - 0.1);
    expect(onShone).not.toHaveBeenCalled();
    await tick(0.2);
    await tick(3);
    expect(onShone).toHaveBeenCalledTimes(1);
  });

  it('plays again for a new key', async () => {
    const view = await render(tile(1));
    await tick(LANDED);
    await view.rerender(tile(2));
    await tick(0.1);
    expect(mockPhone.position.get()).toBeCloseTo(landing(0.1));
  });
});
