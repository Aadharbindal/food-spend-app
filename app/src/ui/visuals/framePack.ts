/**
 * The packed frames of a turning object (assets/visuals/*.frames): the format, read and checked,
 * and the small sums of a turn. Written by docs/design/m3/render3d/pack_frames.py, which
 * describes the bytes. No React and no Skia here, so it is unit-tested on its own.
 */

/** What one decoded frame looks like: the picture on top, its motion map below. In pixels. */
export type FrameLayout = {
  width: number;
  height: number;
  mapTop: number;
  mapWidth: number;
  mapHeight: number;
  /** How far the motion map reaches at full scale. */
  reach: number;
};

export type FramePack = {
  layout: FrameLayout;
  /** Frame `i` is the bytes from `offsets[i]` up to `offsets[i + 1]`. */
  offsets: number[];
};

const MAGIC = 'FPK1';
/** Every WebP file starts with this. */
const WEBP = 'RIFF';
const HEADER = 24;

/** Reads a pack's header and checks every offset. Null when anything about the file is wrong. */
export function parseFramePack(bytes: Uint8Array): FramePack | null {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const startsWith = (word: string, at: number) =>
    at + word.length <= bytes.length &&
    [...word].every((letter, index) => bytes[at + index] === letter.charCodeAt(0));

  if (bytes.length < HEADER || !startsWith(MAGIC, 0)) return null;
  const count = view.getUint32(4, true);
  const firstFrame = HEADER + 4 * (count + 1);
  if (count === 0 || firstFrame > bytes.length) return null;

  const [width, height, mapTop, mapWidth, mapHeight] = [8, 10, 12, 14, 16].map((at) =>
    view.getUint16(at, true),
  ) as [number, number, number, number, number];
  const reach = view.getFloat32(20, true);
  if ([width, height, mapTop, mapWidth, mapHeight].includes(0) || !(reach > 0)) return null;

  const offsets = Array.from({ length: count + 1 }, (_, index) =>
    view.getUint32(HEADER + index * 4, true),
  );
  const sound = offsets.every((offset, index) => {
    const next = offsets[index + 1];
    if (next === undefined) return offset === bytes.length;
    return offset < next && startsWith(WEBP, offset);
  });
  if (offsets[0] !== firstFrame || !sound) return null;
  return { layout: { width, height, mapTop, mapWidth, mapHeight, reach }, offsets };
}

/** The frame nearest to a position in the turn: any number of turns, in either direction. */
export function wrapFrame(position: number, count: number): number {
  'worklet';
  return ((Math.round(position) % count) + count) % count;
}

/**
 * How far (in frames) the turn has gone past a frame, the short way round. At most `limit`: when decoding falls behind, the picture waits rather than being pulled out of shape.
 */
export function aheadOf(position: number, shown: number, count: number, limit = 1): number {
  'worklet';
  const apart = (((position - shown + count / 2) % count) + count) % count;
  return Math.max(-limit, Math.min(limit, apart - count / 2));
}
