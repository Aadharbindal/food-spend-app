import { act, render } from '@testing-library/react-native';
import { useFrameCallback, useSharedValue, type SharedValue } from 'react-native-reanimated';

import { bundledBytes } from './bundledBytes';
import { parseFramePack } from './framePack';
import { addPack, askForFrame, removePack, type FrameAnswer } from './frameWorker';
import { useFramePlayer, type FramePlayer } from './useFramePlayer';

const mockStill = { name: 'still' };
jest.mock('@shopify/react-native-skia', () => ({ useImage: () => mockStill }));
jest.mock('react-native-reanimated', () => ({
  ...jest.requireActual<object>('react-native-reanimated'),
  useFrameCallback: jest.fn(),
}));
jest.mock('./bundledBytes', () => ({ bundledBytes: jest.fn() }));
jest.mock('./framePack', () => ({
  ...jest.requireActual<object>('./framePack'),
  parseFramePack: jest.fn(),
}));

/** The worker, decoding only when the test says so. */
type MockBox = { answer: FrameAnswer | null };
const mockWorker = {
  asked: [] as number[],
  box: { answer: null } as MockBox,
  owed: new Map<MockBox, number>(),
};
jest.mock('./frameWorker', () => ({
  addPack: jest.fn(() => 7),
  removePack: jest.fn(),
  frameRuntime: jest.fn(() => ({})),
  createAnswerBox: () => {
    // Every pack has a box of its own.
    const box: MockBox = { answer: null };
    mockWorker.box = box;
    return { box, getDirty: () => box.answer };
  },
  askForFrame: jest.fn((_w: unknown, _pack: number, frame: number, answer: { box: MockBox }) => {
    mockWorker.asked.push(frame);
    mockWorker.owed.set(answer.box, frame);
  }),
}));

const SOURCE = { pack: 1, still: 2, stillFrame: 0, width: 90, height: 75 };
const COUNT = 10;
const LAYOUT = { width: 90, height: 75, mapTop: 80, mapWidth: 11, mapHeight: 9, reach: 24 };

const frames = { run: (_passed?: number) => undefined as void, active: false };
const latest = {} as { player: FramePlayer; position: SharedValue<number> };

function Probe({ running = true }: { running?: boolean }) {
  const position = useSharedValue(0);
  const player = useFramePlayer(SOURCE, position, running);
  Object.assign(latest, { player, position });
  return null;
}

/** The worker finishes a frame. Returns the picture, to see when it is let go. */
function decoded(frame: number) {
  const image = { frame, dispose: jest.fn() };
  mockWorker.box.answer = { frame, image } as unknown as FrameAnswer;
  return image;
}

/** Turns to `frame`, has it decoded and shown. */
function show(frame: number) {
  latest.position.set(frame / COUNT);
  frames.run();
  const image = decoded(frame);
  frames.run();
  return image;
}

/** Lets Reanimated work out the values that follow from the ones just set. */
const settled = (ms = 20) =>
  act(async () => void (await new Promise((done) => setTimeout(done, ms))));

beforeEach(() => {
  jest.clearAllMocks();
  mockWorker.asked = [];
  jest.mocked(bundledBytes).mockResolvedValue(new Uint8Array(4));
  jest.mocked(parseFramePack).mockReturnValue({
    layout: LAYOUT,
    offsets: Array.from({ length: COUNT + 1 }, (_, index) => index),
  });
  jest.mocked(useFrameCallback).mockImplementation((callback) => {
    frames.run = (passed = 16) =>
      callback({ timestamp: 0, timeSinceFirstFrame: 0, timeSincePreviousFrame: passed });
    return {
      setActive: (active: boolean) => void (frames.active = active),
      isActive: frames.active,
      callbackId: 1,
    };
  });
});

// The real worker answers every request; one left open would keep Jest from ending.
afterEach(() => {
  mockWorker.owed.forEach((frame, box) => (box.answer = { frame, image: null }));
  mockWorker.owed.clear();
});

describe('useFramePlayer', () => {
  it('shows the still, unmoved, until the first frame is decoded', async () => {
    await render(<Probe />);
    expect(latest.player.sheet.get()).toBe(mockStill);
    expect(latest.player.uniforms.get().ahead).toBe(0);
    const image = show(0);
    await settled();
    expect(latest.player.sheet.get()).toBe(image);
    expect(latest.player.uniforms.get()).toMatchObject({ map: [80, 11, 9], reach: 24 });
  });

  it('asks for one frame at a time and skips the ones it is too late for', async () => {
    await render(<Probe />);
    show(0);
    latest.position.set(0.1);
    frames.run();
    // Decoding frame 1 takes so long that the turn has reached frame 4.
    latest.position.set(0.4);
    frames.run();
    frames.run();
    expect(mockWorker.asked).toEqual([0, 1]);
    decoded(1);
    frames.run();
    expect(mockWorker.asked).toEqual([0, 1, 4]);
  });

  it('moves the picture between frames instead of blending', async () => {
    await render(<Probe />);
    show(3);
    latest.position.set(0.33);
    await settled();
    expect(latest.player.uniforms.get().ahead).toBeCloseTo(0.3);
    latest.position.set(1.28); // a turn later, just before the same frame
    await settled();
    expect(latest.player.uniforms.get().ahead).toBeCloseTo(-0.2);
  });

  it('dissolves the light of one frame into its neighbour, both at the same position', async () => {
    await render(<Probe />);
    const first = show(3);
    frames.run(200);
    const second = show(4);
    latest.position.set(0.38);
    frames.run(40);
    await settled();
    expect(latest.player.sheet.get()).toBe(second);
    expect(latest.player.last.get()).toBe(first);
    const { ahead, aheadLast, fresh } = latest.player.uniforms.get();
    expect(ahead).toBeCloseTo(-0.2);
    expect(aheadLast).toBeCloseTo(0.8);
    expect(fresh).toBeCloseTo(40 / 160);
    frames.run(200);
    await settled();
    expect(latest.player.uniforms.get().fresh).toBe(1);
  });

  it.each([
    ['frames were skipped', 6, 200],
    ['the turn is fast', 4, 0],
  ])('shows the new frame at once when %s', async (_, frame, passed) => {
    await render(<Probe />);
    show(3);
    frames.run(passed);
    const image = show(frame);
    await settled();
    expect(latest.player.uniforms.get().fresh).toBe(1);
    expect(latest.player.last.get()).toBe(image);
  });

  it('never keeps more than three pictures, and lets go of the oldest', async () => {
    await render(<Probe />);
    const images = [0, 1, 2, 3, 4].map(show);
    expect(images.map(({ dispose }) => dispose.mock.calls.length)).toEqual([1, 1, 0, 0, 0]);
  });

  it('keeps the last picture when a frame cannot be decoded', async () => {
    await render(<Probe />);
    const image = show(0);
    latest.position.set(0.1);
    frames.run();
    mockWorker.box.answer = { frame: 1, image: null };
    frames.run();
    await settled();
    expect(latest.player.sheet.get()).toBe(image);
  });

  it.each([
    ['broken', () => jest.mocked(parseFramePack).mockReturnValue(null)],
    ['missing', () => jest.mocked(bundledBytes).mockRejectedValue(new Error('gone'))],
  ])('stays on the still when the pack is %s', async (_, arrange) => {
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => undefined);
    arrange();
    await render(<Probe />);
    expect(frames.active).toBe(false);
    expect(addPack).not.toHaveBeenCalled();
    expect(latest.player.sheet.get()).toBe(mockStill);
    expect(latest.player.pack).toBe('failed');
    // Said in development, and nothing in it that could identify anyone.
    expect(warn).toHaveBeenCalledWith(expect.stringMatching(/^The frames of a 3D visual/));
  });

  it('frees every picture with the visual, the one still being decoded too', async () => {
    const { unmount } = await render(<Probe />);
    const images = [show(0), show(1)];
    latest.position.set(0.2);
    frames.run();
    await act(async () => unmount());
    const late = decoded(2);
    await settled(80);
    expect([...images, late].map(({ dispose }) => dispose.mock.calls.length)).toEqual([1, 1, 1]);
  });

  it('decodes nothing while stopped and frees the pack', async () => {
    const { rerender, unmount } = await render(<Probe />);
    show(0);
    await rerender(<Probe running={false} />);
    expect(frames.active).toBe(false);
    await rerender(<Probe />);
    await act(async () => unmount());
    expect(removePack).toHaveBeenCalledWith(7);
    expect(askForFrame).toHaveBeenCalledTimes(1);
  });
});
