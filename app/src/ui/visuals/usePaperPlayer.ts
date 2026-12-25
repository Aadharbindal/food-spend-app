import type { SkPicture } from '@shopify/react-native-skia';
import { useEffect, useMemo } from 'react';
import { useAnimatedReaction, useSharedValue, type SharedValue } from 'react-native-reanimated';

import type { PaperPicture } from './paperAtlas';
import type { View } from './paperMesh';
import type { PaperMoment, PaperScene } from './paperScenes';
import { addPaper, askForPaper, newPaper, removePaper, type Paper } from './paperWorker';
import { retire } from './retire';

/**
 * Shows a paper scene at `moment`, drawn on its own thread. One picture is asked for at a time
 * and always the moment wanted now, so a slow phone skips moments and never slows the story.
 * Nothing runs while the moment stands still.
 */
export function usePaperPlayer(
  scene: PaperScene,
  picture: PaperPicture | null,
  { width, height, zoom }: View,
  moment: SharedValue<PaperMoment>,
): SharedValue<SkPicture | null> {
  const paper = useMemo(() => (picture === null ? null : newPaper()), [picture]);
  // Declared before the reaction below, so the worker has the atlas before it is asked to draw.
  useEffect(() => {
    if (paper === null || picture === null) return;
    addPaper(paper, picture);
    return () => removePaper(paper);
  }, [paper, picture]);

  const shown = useSharedValue<SkPicture | null>(null);
  const replaced = useSharedValue<SkPicture[]>([]);
  const wanted = useSharedValue(0);
  /** The request under way, or 0. */
  const asked = useSharedValue(0);
  /** What to draw from now on, read afresh by every request: the scene may have changed. */
  const job = useSharedValue<{ paper: Paper; scene: PaperScene; view: View } | null>(null);

  useAnimatedReaction(
    () => moment.value,
    () => {
      job.set(paper && width > 0 ? { paper, scene, view: { width, height, zoom } } : null);
      wanted.set(wanted.get() + 1);
      const ask = () => {
        const now = job.get();
        if (now === null) return;
        asked.set(wanted.get());
        askForPaper(now.paper, asked.get(), now.scene, moment.get(), now.view);
        requestAnimationFrame(() => collect(now.paper));
      };
      const collect = (from: Paper) => {
        const answer = from.answer.getDirty();
        if (answer?.ask !== asked.get()) {
          requestAnimationFrame(() => collect(from));
          return;
        }
        asked.set(0);
        if (answer.picture) {
          const old = shown.get();
          shown.set(answer.picture);
          retire(replaced, old);
        }
        if (wanted.get() !== answer.ask) ask();
      };
      if (asked.get() === 0) ask();
    },
  );
  return shown;
}
