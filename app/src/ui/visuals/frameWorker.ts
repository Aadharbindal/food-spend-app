/**
 * The thread that turns packed WebP frames into pictures, so neither the JS nor the UI thread
 * ever waits for a decode. The UI thread asks for a frame with `askForFrame` and picks the answer
 * up from the player's `answer` on a later screen refresh.
 */
import { Skia, type SkImage } from '@shopify/react-native-skia';
import {
  createSynchronizable,
  createWorkletRuntime,
  scheduleOnRuntime,
  type Synchronizable,
  type WorkletRuntime,
} from 'react-native-worklets';

/** A decoded frame, or the news that it could not be decoded (`image` null). */
export type FrameAnswer = { frame: number; image: SkImage | null };
export type AnswerBox = Synchronizable<FrameAnswer | null>;

type WorkerPacks = Record<number, { bytes: Uint8Array; offsets: number[] } | undefined>;
/** The worker's own memory: packs stay there, so asking for a frame never copies one. */
type WorkerGlobal = { __framePacks?: WorkerPacks };

let runtime: WorkletRuntime | undefined;
let nextPack = 1;

/** Started with the first pack, so an app run without a 3D visual never pays for it. */
export function frameRuntime(): WorkletRuntime {
  runtime ??= createWorkletRuntime({ name: 'frame-decoder' });
  return runtime;
}

export function createAnswerBox(): AnswerBox {
  return createSynchronizable<FrameAnswer | null>(null);
}

/** Hands a pack to the worker. Returns the number it is known by there. */
export function addPack(bytes: Uint8Array, offsets: number[]): number {
  const id = nextPack++;
  scheduleOnRuntime(frameRuntime(), () => {
    'worklet';
    const worker = globalThis as WorkerGlobal;
    worker.__framePacks = { ...worker.__framePacks, [id]: { bytes, offsets } };
  });
  return id;
}

export function removePack(id: number): void {
  scheduleOnRuntime(frameRuntime(), () => {
    'worklet';
    const packs = (globalThis as WorkerGlobal).__framePacks;
    if (packs) packs[id] = undefined;
  });
}

/** Decodes one frame of a pack on the worker and leaves it in `answer`. */
export function askForFrame(
  worker: WorkletRuntime,
  pack: number,
  frame: number,
  answer: AnswerBox,
): void {
  'worklet';
  scheduleOnRuntime(worker, () => {
    'worklet';
    let image: SkImage | null = null;
    const packed = (globalThis as WorkerGlobal).__framePacks?.[pack];
    if (packed) {
      // `fromBytes` takes the whole underlying buffer, so the frame needs a buffer of its own.
      const data = Skia.Data.fromBytes(
        packed.bytes.slice(packed.offsets[frame], packed.offsets[frame + 1]),
      );
      const encoded = Skia.Image.MakeImageFromEncoded(data);
      if (encoded) {
        // An encoded image is decoded when first drawn: this draws it here, into plain memory.
        const surface = Skia.Surface.Make(encoded.width(), encoded.height());
        surface?.getCanvas().drawImage(encoded, 0, 0);
        image = surface?.makeImageSnapshot() ?? null;
        surface?.dispose();
        encoded.dispose();
      }
      data.dispose();
    }
    answer.setBlocking({ frame, image });
  });
}
