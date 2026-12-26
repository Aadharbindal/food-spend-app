/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import * as SplashScreen from 'expo-splash-screen';
import { Text } from 'react-native';

import { useCovered } from '@/ui/motion/curtain';
import type { MotionPolicy } from '@/ui/motion/useMotionPolicy';
import { tokens } from '@/ui/tokens';
import type { PackState } from '@/ui/visuals/useFramePlayer';

import { launch, LaunchFilm } from './LaunchFilm';

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('@/ui/motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));
jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../../ui/testing/skiaMock').skiaMock(),
);
jest.mock('expo-splash-screen', () => ({ hide: jest.fn(), setOptions: jest.fn() }));
const mockFrames: { pack: PackState } = { pack: 'ready' };
jest.mock('@/ui/visuals/useFramePlayer', () => ({
  useFramePlayer: () => ({ sheet: { value: null }, pack: mockFrames.pack }),
}));

const { patience, readyPatience, buildPatience, ends, leaves, uncovers } = tokens.motion.launch;
/** The app's own clock and Reanimated's both have to come round. */
const SLACK = 150;

/** Something in the app that moves, as `useVisualClock` and `useEntrance` see it. */
function Moving() {
  return <Text>{useCovered() ? 'waits' : 'moves'}</Text>;
}
const app = (ready: boolean) => (
  <LaunchFilm ready={ready}>
    <Text>Home</Text>
    <Moving />
  </LaunchFilm>
);
const film = () => screen.queryByTestId('launch-film', { includeHiddenElements: true });
const pass = (ms: number) => act(async () => void (await jest.advanceTimersByTimeAsync(ms)));

/** JavaScript is idle at once, unless a test keeps it busy building the first screen. */
const idle = { busy: false };
beforeEach(() => {
  idle.busy = false;
  globalThis.requestIdleCallback = (callback, options) =>
    setTimeout(
      () => callback({ didTimeout: idle.busy, timeRemaining: () => 0 }),
      idle.busy ? options?.timeout : 0,
    ) as unknown as number;
  globalThis.cancelIdleCallback = (handle) => clearTimeout(handle);
  jest.useFakeTimers();
  jest.clearAllMocks();
  launch.filmShown = false;
  Object.assign(mockPolicy, { reduced: false, lowRam: false });
  mockFrames.pack = 'ready';
});
afterEach(() => jest.useRealTimers());

describe('the opening film', () => {
  it('takes over from the splash screen, then makes way for the app', async () => {
    await render(app(true));
    expect(SplashScreen.hide).toHaveBeenCalledTimes(1);
    await pass(ends - SLACK);
    expect(film()).toBeOnTheScreen();
    await pass(2 * SLACK);
    await pass(leaves + SLACK);
    expect(film()).toBeNull();
    expect(screen.getByText('Home')).toBeOnTheScreen();
  });

  it('lets a screen reader read the app under it from the start', async () => {
    await render(app(true));
    expect(film()).toBeOnTheScreen();
    expect(screen.queryByTestId('launch-film')).toBeNull();
    expect(screen.getByText('Home')).toBeOnTheScreen();
  });

  it('stays on the finished logo until the app is ready', async () => {
    const view = await render(app(false));
    await pass(ends + leaves + 2000);
    expect(film()).toBeOnTheScreen();
    await view.rerender(app(true));
    await pass(10);
    await pass(leaves + SLACK);
    expect(film()).toBeNull();
  });

  it('stays until the first screen of an app that was late is built, but not for ever', async () => {
    const view = await render(app(false));
    await pass(ends + SLACK);
    idle.busy = true;
    await view.rerender(app(true));
    await pass(buildPatience - 10);
    expect(film()).toBeOnTheScreen();
    expect(screen.getByText('waits')).toBeOnTheScreen();
    await pass(20);
    await pass(leaves + SLACK);
    expect(film()).toBeNull();
  });

  it('keeps the app still until it makes way for it', async () => {
    await render(app(true));
    await pass(ends - SLACK);
    expect(screen.getByText('waits')).toBeOnTheScreen();
    await pass(SLACK + 10);
    expect(film()).toBeOnTheScreen();
    expect(screen.getByText('waits')).toBeOnTheScreen();
    await pass(leaves * uncovers + 10);
    expect(film()).toBeOnTheScreen();
    expect(screen.getByText('moves')).toBeOnTheScreen();
  });

  it('plays to its end when its frames come while the app waits for them', async () => {
    mockFrames.pack = 'loading';
    const view = await render(app(true));
    await pass(readyPatience - SLACK);
    expect(SplashScreen.hide).not.toHaveBeenCalled();
    mockFrames.pack = 'ready';
    await view.rerender(app(true));
    expect(SplashScreen.hide).toHaveBeenCalledTimes(1);
    await pass(patience);
    expect(film()).toBeOnTheScreen();
  });

  it('keeps a ready app waiting for its frames only shortly, and stays away then', async () => {
    mockFrames.pack = 'loading';
    const view = await render(app(false));
    await pass(200);
    await view.rerender(app(true));
    await pass(readyPatience);
    expect(film()).toBeNull();
    expect(SplashScreen.hide).toHaveBeenCalledTimes(1);
    expect(screen.getByText('moves')).toBeOnTheScreen();
  });

  it('ends at a touch', async () => {
    await render(app(true));
    await pass(200);
    await fireEvent.press(screen.getByTestId('launch-skip', { includeHiddenElements: true }));
    await pass(leaves + SLACK);
    expect(film()).toBeNull();
  });

  it('does not end at a touch while the app has nothing to show', async () => {
    await render(app(false));
    await fireEvent.press(screen.getByTestId('launch-skip', { includeHiddenElements: true }));
    await pass(leaves + SLACK);
    expect(film()).toBeOnTheScreen();
  });

  it.each([
    ['cannot be read', 'failed', 0],
    ['take too long', 'loading', patience],
  ] as const)('is left out when its frames %s', async (_, pack, wait) => {
    mockFrames.pack = pack;
    const view = await render(app(false));
    await pass(wait);
    expect(film()).toBeNull();
    // The splash screen is still up: there is nothing else to see yet.
    expect(SplashScreen.hide).not.toHaveBeenCalled();
    await view.rerender(app(true));
    expect(SplashScreen.hide).toHaveBeenCalledTimes(1);
  });

  it.each([['reduced'], ['lowRam']] as const)('is left out for %s', async (setting) => {
    mockPolicy[setting] = true;
    await render(app(true));
    expect(film()).toBeNull();
    expect(SplashScreen.hide).toHaveBeenCalledTimes(1);
  });

  it('plays once: whoever comes back to the app goes straight in', async () => {
    const first = await render(app(true));
    await first.unmount();
    await render(app(true));
    expect(film()).toBeNull();
  });
});
