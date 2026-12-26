import { act, render } from '@testing-library/react-native';
import { useSharedValue, type SharedValue } from 'react-native-reanimated';
import type { SkPicture } from '@shopify/react-native-skia';

import type { PaperPicture } from './paperAtlas';
import type { PaperMoment, PaperScene } from './paperScenes';
import { addPaper, removePaper, type PaperAnswer } from './paperWorker';
import { usePaperPlayer } from './usePaperPlayer';

/** The worker, drawing only when the test says so. */
const mockWorker: {
  asked: { ask: number; at: number; scene: string; width: number }[];
  answer: PaperAnswer | null;
} = {
  asked: [],
  answer: null,
};
jest.mock('./paperWorker', () => ({
  newPaper: () => ({ id: 1, answer: { getDirty: () => mockWorker.answer } }),
  addPaper: jest.fn(),
  removePaper: jest.fn(),
  askForPaper: (
    _paper: unknown,
    ask: number,
    scene: string,
    { at }: PaperMoment,
    { width }: { width: number },
  ) => void mockWorker.asked.push({ ask, at, scene, width }),
}));

const PICTURE = {} as PaperPicture;
const VIEW = { width: 300, height: 200, zoom: 1 };
const latest = {} as { shown: SharedValue<SkPicture | null>; moment: SharedValue<PaperMoment> };

function Probe({
  picture = PICTURE,
  scene = 'drop',
  width = VIEW.width,
}: {
  picture?: PaperPicture | null;
  scene?: PaperScene;
  width?: number;
}) {
  const moment = useSharedValue<PaperMoment>({ at: 0, seconds: 0, total: 5 });
  const shown = usePaperPlayer(scene, picture, { ...VIEW, width }, moment);
  Object.assign(latest, { shown, moment });
  return null;
}

/** Lets Reanimated and the waiting for answers go on for a few screen refreshes. */
const settled = () => act(async () => void (await new Promise((done) => setTimeout(done, 80))));

async function moveTo(at: number) {
  latest.moment.set({ at, seconds: 0, total: 5 });
  await settled();
}

/** The worker finishes the newest request. Returns the picture, to see when it is let go. */
async function drawn(): Promise<{ dispose: jest.Mock }> {
  const picture = { dispose: jest.fn() };
  const ask = mockWorker.asked.at(-1)?.ask ?? 0;
  mockWorker.answer = { ask, picture: picture as unknown as SkPicture };
  await settled();
  return picture;
}

beforeEach(() => {
  jest.clearAllMocks();
  Object.assign(mockWorker, { asked: [], answer: null });
});

// An unanswered request would keep looking for its answer after the test.
afterEach(drawn);

it('asks for one picture at a time, and next for the newest moment only', async () => {
  await render(<Probe />);
  await settled();
  expect(mockWorker.asked).toHaveLength(1);
  await moveTo(1);
  await moveTo(2);
  expect(mockWorker.asked).toHaveLength(1);

  const first = await drawn();
  expect(latest.shown.get()).toBe(first);
  expect(mockWorker.asked.map(({ at }) => at)).toEqual([0, 2]);
});

it('asks for nothing more while the moment stands still', async () => {
  await render(<Probe />);
  await settled();
  await drawn();
  await settled();
  expect(mockWorker.asked).toHaveLength(1);
});

it('draws again for a stage of another size, also while the moment stands still', async () => {
  const view = await render(<Probe />);
  await settled();
  await drawn();
  await view.rerender(<Probe width={411} />);
  await settled();
  expect(mockWorker.asked.map(({ width }) => width)).toEqual([300, 411]);
});

it('keeps the last picture when a scene could not be drawn, and lets old ones go', async () => {
  await render(<Probe />);
  await settled();
  const pictures = [await drawn()];
  for (const at of [1, 2, 3]) {
    await moveTo(at);
    pictures.push(await drawn());
  }
  expect(pictures.map(({ dispose }) => dispose.mock.calls.length)).toEqual([1, 0, 0, 0]);

  await moveTo(4);
  mockWorker.answer = { ask: mockWorker.asked.at(-1)?.ask ?? 0, picture: null };
  await settled();
  expect(latest.shown.get()).toBe(pictures[3]);
});

it('goes over to a new scene, even with the old one still being drawn', async () => {
  const view = await render(<Probe />);
  await settled();
  await view.rerender(<Probe scene="stack" picture={{ ...PICTURE }} />);
  await moveTo(1);
  expect(mockWorker.asked.map(({ scene }) => scene)).toEqual(['drop']);
  await drawn();
  await drawn();
  await moveTo(2);
  expect(mockWorker.asked.slice(1).every(({ scene }) => scene === 'stack')).toBe(true);
  expect(mockWorker.asked.at(-1)?.at).toBe(2);
});

it('takes the atlas off the worker with the visual, and waits for one to exist', async () => {
  const view = await render(<Probe picture={null} />);
  await settled();
  expect(addPaper).not.toHaveBeenCalled();
  expect(mockWorker.asked).toHaveLength(0);
  await view.rerender(<Probe />);
  await settled();
  expect(addPaper).toHaveBeenCalledTimes(1);
  await view.unmount();
  expect(removePaper).toHaveBeenCalledTimes(1);
});
