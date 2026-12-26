import { act, render } from '@testing-library/react-native';
import { AppState, type AppStateStatus } from 'react-native';
import { measure, useFrameCallback } from 'react-native-reanimated';

import { CurtainContext } from './curtain';
import type { MotionPolicy } from './useMotionPolicy';
import { useVisualClock, type VisualClock } from './useVisualClock';

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('react-native-reanimated', () => ({
  ...jest.requireActual<object>('react-native-reanimated'),
  measure: jest.fn(),
  useFrameCallback: jest.fn(),
}));
jest.mock('./useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

const mockScreen = { focused: true };
jest.mock('expo-router', () => ({ useIsFocused: () => mockScreen.focused }));

/** The frame callback the clock registered, driven by hand, and whether it is switched on. */
const frames = { run: (_ms: number) => undefined as void, active: false };
let clock: VisualClock;
let appState: (state: AppStateStatus) => void;

function Probe({ still }: { still?: number }) {
  const current = useVisualClock(still);
  // The test reads what the last render returned.
  Object.assign(latest, { clock: current });
  return null;
}
const latest: { clock?: VisualClock } = {};

function play(milliseconds: number, step = 1000 / 60) {
  for (let passed = 0; passed < milliseconds; passed += step) if (frames.active) frames.run(step);
  clock = latest.clock as VisualClock;
  return clock.seconds.get();
}

beforeEach(() => {
  Object.assign(mockPolicy, { reduced: false, lowRam: false });
  mockScreen.focused = true;
  jest.mocked(measure).mockReturnValue(at(100));
  jest.mocked(useFrameCallback).mockImplementation((callback) => {
    frames.run = (ms) =>
      callback({ timestamp: 0, timeSinceFirstFrame: 0, timeSincePreviousFrame: ms });
    return {
      setActive: (active: boolean) => void (frames.active = active),
      isActive: frames.active,
      callbackId: 1,
    };
  });
  jest.spyOn(AppState, 'addEventListener').mockImplementation((_, listener) => {
    appState = listener as typeof appState;
    return { remove: jest.fn() } as unknown as ReturnType<typeof AppState.addEventListener>;
  });
});
afterEach(() => jest.restoreAllMocks());

/** A 400 dp tall view whose top is `pageY` down the window. */
function at(pageY: number) {
  return { x: 0, y: 0, width: 360, height: 400, pageX: 0, pageY };
}

describe('useVisualClock', () => {
  it.each([60, 90, 120])('keeps real time on a %i Hz screen', async (rate) => {
    await render(<Probe />);
    expect(play(2000, 1000 / rate)).toBeCloseTo(2, 1);
  });

  it('draws about 30 times a second under 3 GiB of RAM, at the same speed', async () => {
    mockPolicy.lowRam = true;
    await render(<Probe />);
    const seen = new Set<number>();
    for (let frame = 0; frame < 60; frame++) seen.add(play(16));
    expect(seen.size).toBeLessThanOrEqual(31);
    expect(clock.seconds.get()).toBeCloseTo(1, 1);
  });

  it('stops while its screen is not focused', async () => {
    const { rerender } = await render(<Probe />);
    const before = play(500);
    mockScreen.focused = false;
    await rerender(<Probe />);
    expect(play(500)).toBe(before);
    expect(clock.running).toBe(false);
    expect(clock.visible.get()).toBe(false);
  });

  it('stops in the background and goes on from the same moment', async () => {
    await render(<Probe />);
    const before = play(500);
    await act(async () => appState('background'));
    expect(play(500)).toBe(before);
    await act(async () => appState('active'));
    expect(play(500)).toBeCloseTo(before + 0.5, 1);
  });

  it('stands still behind the opening film', async () => {
    const behind = (covered: boolean) => (
      <CurtainContext value={covered}>
        <Probe />
      </CurtainContext>
    );
    const { rerender } = await render(behind(true));
    expect(play(500)).toBe(0);
    await rerender(behind(false));
    expect(play(500)).toBeCloseTo(0.5, 1);
  });

  it('stops while scrolled out of the window', async () => {
    await render(<Probe />);
    const before = play(500);
    jest.mocked(measure).mockReturnValue(at(-401));
    const gone = play(1000);
    // It looks four times a second, so it notices within a quarter of one.
    expect(gone - before).toBeLessThan(0.3);
    expect(play(1000)).toBe(gone);
    jest.mocked(measure).mockReturnValue(at(-399));
    expect(play(1000)).toBeGreaterThan(gone);
  });

  it('holds the finished picture under Reduce motion', async () => {
    mockPolicy.reduced = true;
    await render(<Probe still={3} />);
    expect(play(1000)).toBe(3);
    expect(clock.running).toBe(false);
  });

  it('takes a short step after a stall instead of jumping', async () => {
    await render(<Probe />);
    const before = play(100);
    frames.run(5000);
    expect(clock.seconds.get() - before).toBeLessThanOrEqual(0.25);
  });
});
