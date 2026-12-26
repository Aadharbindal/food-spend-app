/**
 * Paper scenes are posed, lit and recorded on the visuals' own thread: hundreds of vertices a
 * frame are too slow for the UI thread, which has scrolling and touches to look after. The UI
 * thread sends a few numbers and picks the finished picture up from `answer`.
 */
import type { SkPicture } from '@shopify/react-native-skia';
import {
  createSynchronizable,
  scheduleOnRuntime,
  type Synchronizable,
  type WorkletRuntime,
} from 'react-native-worklets';

import { recordPaper } from './drawSheets';
import { frameRuntime } from './frameWorker';
import type { PaperPicture } from './paperAtlas';
import type { View } from './paperMesh';
import type { PaperMoment, PaperScene } from './paperScenes';

/** The picture of request number `ask`; null when its paper had already gone. */
export type PaperAnswer = { ask: number; picture: SkPicture | null };
export type PaperAnswerBox = Synchronizable<PaperAnswer | null>;

/** The worker's own memory: the atlas and the code stay there, so a request is only numbers. */
type WorkerGlobal = {
  __papers?: Record<number, PaperPicture | undefined>;
  __recordPaper?: typeof recordPaper;
};

export type Paper = { id: number; answer: PaperAnswerBox; worker: WorkletRuntime };

let nextPaper = 1;

/** A name for a scene's paper on the worker, and the box its pictures come back in. */
export function newPaper(): Paper {
  return {
    id: nextPaper++,
    answer: createSynchronizable<PaperAnswer | null>(null),
    worker: frameRuntime(),
  };
}

/** Hands a scene's atlas to the worker. */
export function addPaper({ id, worker }: Paper, picture: PaperPicture): void {
  scheduleOnRuntime(worker, () => {
    'worklet';
    const memory = globalThis as WorkerGlobal;
    memory.__recordPaper ??= recordPaper;
    memory.__papers = { ...memory.__papers, [id]: picture };
  });
}

export function removePaper({ id, worker }: Paper): void {
  scheduleOnRuntime(worker, () => {
    'worklet';
    const papers = (globalThis as WorkerGlobal).__papers;
    if (papers) papers[id] = undefined;
  });
}

/** Has one moment of a scene drawn. */
export function askForPaper(
  { id, answer, worker }: Paper,
  ask: number,
  scene: PaperScene,
  moment: PaperMoment,
  view: View,
): void {
  'worklet';
  scheduleOnRuntime(worker, () => {
    'worklet';
    const { __papers, __recordPaper } = globalThis as WorkerGlobal;
    const picture = __papers?.[id];
    answer.setBlocking({
      ask,
      picture: picture && __recordPaper ? __recordPaper(scene, moment, view, picture) : null,
    });
  });
}
