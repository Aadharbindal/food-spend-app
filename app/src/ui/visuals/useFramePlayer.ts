/**
 * Plays a packed turn (framePack.ts): give it a position in the turn and it shows the nearest
 * frame, decoded on its own thread. One frame is asked for at a time and always the one wanted
 * now, so slow decoding skips frames and never slows the turn. At most four decoded pictures
 * exist: the one drawn, two just replaced (the screen may still be reading them) and the next.
 *
 * A shiny object's light jumps from frame to frame while its shape glides. `last` and `fresh` let
 * a shader dissolve the light: both frames are drawn at the same position, so no edge softens.
 */
import { useImage, type SkImage } from '@shopify/react-native-skia';
import { useEffect, useState } from 'react';
import { useDerivedValue, useFrameCallback, useSharedValue } from 'react-native-reanimated';
import type { SharedValue } from 'react-native-reanimated';

import { tokens } from '../tokens';
import { bundledBytes } from './bundledBytes';
import { aheadOf, parseFramePack, wrapFrame, type FrameLayout } from './framePack';
import {
  addPack,
  askForFrame,
  createAnswerBox,
  frameRuntime,
  removePack,
  type AnswerBox,
} from './frameWorker';
import { retire } from './retire';

export type FrameSource = {
  /** The bundled `.frames` file. */
  pack: number;
  /** The picture shown until the pack is ready, or for good when it cannot be read. */
  still: number;
  /** Which frame of the turn `still` is. */
  stillFrame: number;
  /** The picture's size in pixels. */
  width: number;
  height: number;
};

type LoadedPack = {
  id: number;
  count: number;
  layout: FrameLayout;
  answer: AnswerBox;
};

/** Loads a pack for as long as the component lives; null until then, or if it is unreadable. */
function useLoadedPack(module: number, wanted: boolean): LoadedPack | null {
  const [loaded, setLoaded] = useState<LoadedPack | null>(null);
  useEffect(() => {
    if (!wanted) return;
    let id: number | null = null;
    let gone = false;
    bundledBytes(module)
      .then((bytes) => {
        const pack = parseFramePack(bytes);
        if (gone || pack === null) return;
        id = addPack(bytes, pack.offsets);
        const count = pack.offsets.length - 1;
        setLoaded({ id, count, layout: pack.layout, answer: createAnswerBox() });
      })
      // The still stays up: the picture is right, it only does not turn.
      .catch(() => undefined);
    return () => {
      gone = true;
      if (id !== null) removePack(id);
      setLoaded(null);
    };
  }, [module, wanted]);
  return loaded;
}

const { dissolve, shortest } = tokens.motion.frames;
/** The last frame is followed this far while it dissolves (frames). */
const LAST_REACH = 2;

export type FramePlayer = {
  /** The decoded sheet to draw: the picture with its motion map below. */
  sheet: SharedValue<SkImage | null>;
  /** The sheet before it. */
  last: SharedValue<SkImage | null>;
  /** The uniforms of the `look` shader function (shaders.ts) that go with it. */
  uniforms: SharedValue<{
    size: number[];
    map: number[];
    reach: number;
    ahead: number;
    /** `ahead` for `last`, and how far `sheet` has taken over from it, 0 to 1. */
    aheadLast: number;
    fresh: number;
  }>;
};

/**
 * @param position where in the turn to be, in turns (any number, either direction)
 * @param running  whether anything moves now; when false the picture shown stays
 */
export function useFramePlayer(
  source: FrameSource,
  position: SharedValue<number>,
  running: boolean,
): FramePlayer {
  const still = useImage(source.still);
  const loaded = useLoadedPack(source.pack, running);
  const picture = useSharedValue<SkImage | null>(null);
  const shown = useSharedValue(source.stillFrame);
  const asked = useSharedValue(-1);
  const replaced = useSharedValue<SkImage[]>([]);
  /** The frame before, if it is the neighbour of the one shown and so can dissolve into it. */
  const before = useSharedValue<{ picture: SkImage; frame: number; fade: number } | null>(null);
  /** How long (ms) the picture shown has been up. */
  const age = useSharedValue(0);
  const worker = loaded ? frameRuntime() : null;

  const callback = useFrameCallback(({ timeSincePreviousFrame }) => {
    if (!loaded || !worker) return;
    age.set(age.get() + (timeSincePreviousFrame ?? 0));
    if (asked.get() >= 0) {
      const answer = loaded.answer.getDirty();
      if (answer?.frame !== asked.get()) return; // still decoding
      asked.set(-1);
      if (answer.image) {
        const old = picture.get();
        const next = Math.abs(aheadOf(answer.frame, shown.get(), loaded.count, 2)) === 1;
        before.set(
          old && next && age.get() >= shortest
            ? { picture: old, frame: shown.get(), fade: Math.min(dissolve, age.get()) }
            : null,
        );
        age.set(0);
        picture.set(answer.image);
        shown.set(answer.frame);
        retire(replaced, old);
      }
    }
    const wanted = wrapFrame(position.get() * loaded.count, loaded.count);
    if (wanted === shown.get() && picture.get()) return;
    asked.set(wanted);
    askForFrame(worker, loaded.id, wanted, loaded.answer);
  }, false);

  useEffect(() => {
    // Nothing asked of an earlier pack will be answered now.
    asked.set(-1);
    callback.setActive(running && loaded !== null);
    return () => callback.setActive(false);
  }, [callback, running, loaded, asked]);

  const sheet = useDerivedValue(() => picture.value ?? still);
  const last = useDerivedValue(() => before.value?.picture ?? sheet.value);
  const { width, height } = source;
  const uniforms = useDerivedValue(() => {
    const layout = loaded?.layout;
    return {
      size: [width, height],
      map: layout ? [layout.mapTop, layout.mapWidth, layout.mapHeight] : [height, 1, 1],
      reach: layout?.reach ?? 0,
      ahead:
        loaded && picture.value !== null
          ? aheadOf(position.value * loaded.count, shown.value, loaded.count)
          : 0,
      aheadLast:
        loaded && before.value
          ? aheadOf(position.value * loaded.count, before.value.frame, loaded.count, LAST_REACH)
          : 0,
      fresh: before.value ? Math.min(1, age.value / before.value.fade) : 1,
    };
  });
  return { sheet, last, uniforms };
}
