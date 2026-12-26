import { aheadOf, parseFramePack, wrapFrame } from './framePack';
import { FILM_FRAMES } from './launchMotion';

const { readFileSync } = jest.requireActual<{ readFileSync: (path: string) => Uint8Array }>('fs');

/** A pack with the given frame sizes, each "frame" starting like a WebP file. */
function packOf(sizes: number[], edit?: (view: DataView, offsetsAt: number) => void): Uint8Array {
  const offsetsAt = 24;
  const start = offsetsAt + 4 * (sizes.length + 1);
  const total = sizes.reduce((sum, size) => sum + size, start);
  const bytes = new Uint8Array(total);
  const view = new DataView(bytes.buffer);
  bytes.set([...'FPK1'].map((letter) => letter.charCodeAt(0)));
  view.setUint32(4, sizes.length, true);
  [90, 75, 80, 11, 9].forEach((value, index) => view.setUint16(8 + index * 2, value, true));
  view.setFloat32(20, 24, true);
  let at = start;
  [...sizes, 0].forEach((size, index) => {
    view.setUint32(24 + index * 4, at, true);
    if (size > 0) bytes.set([0x52, 0x49, 0x46, 0x46], at);
    at += size;
  });
  edit?.(view, 24);
  return bytes;
}

describe('parseFramePack', () => {
  it('reads the layout and where every frame lies', () => {
    const bytes = packOf([20, 30, 40]);
    const pack = parseFramePack(bytes);
    expect(pack?.layout).toEqual({
      width: 90,
      height: 75,
      mapTop: 80,
      mapWidth: 11,
      mapHeight: 9,
      reach: 24,
    });
    expect(pack?.offsets).toHaveLength(4);
    expect(pack?.offsets[3]).toBe(bytes.length);
  });

  it.each<[string, Uint8Array]>([
    ['nothing', new Uint8Array(0)],
    ['a file too short for its header', packOf([20]).slice(0, 20)],
    ['another kind of file', new Uint8Array(200)],
    ['no frames', packOf([])],
    ['a frame count larger than the file', packOf([20], (view) => view.setUint32(4, 9e6, true))],
    ['a file cut short', packOf([20, 30]).slice(0, -5)],
    ['frames out of order', packOf([20, 30], (view, at) => view.setUint32(at + 4, 9, true))],
    ['a frame that is not a picture', packOf([20, 30], (view) => view.setUint8(36, 0))],
    ['no size', packOf([20], (view) => view.setUint16(8, 0, true))],
  ])('refuses %s', (_, bytes) => {
    expect(parseFramePack(bytes)).toBeNull();
  });

  it.each([
    ['kadhai', 120, { width: 900, height: 750 }],
    ['tile', 288, { width: 560, height: 560 }],
    ['launch', FILM_FRAMES, { width: 720, height: 720 }],
  ])('reads the bundled %s pack', (name, count, size) => {
    // Jest runs from the app's root.
    const pack = parseFramePack(new Uint8Array(readFileSync(`assets/visuals/${name}.frames`)));
    expect(pack?.offsets).toHaveLength(count + 1);
    expect(pack?.layout).toMatchObject(size);
  });
});

describe('the turn', () => {
  it('wraps any position to a real frame, both ways', () => {
    expect(wrapFrame(0, 120)).toBe(0);
    expect(wrapFrame(119.4, 120)).toBe(119);
    expect(wrapFrame(119.6, 120)).toBe(0);
    expect(wrapFrame(-1, 120)).toBe(119);
    expect(wrapFrame(1201, 120)).toBe(1);
  });

  it('says how far the turn is from the frame shown, the short way round', () => {
    expect(aheadOf(5.25, 5, 120)).toBeCloseTo(0.25);
    expect(aheadOf(119.75, 0, 120)).toBeCloseTo(-0.25);
    expect(aheadOf(120.25, 0, 120)).toBeCloseTo(0.25);
    // A decoder that fell behind: the picture is moved one frame at most, never torn apart.
    expect(aheadOf(9, 5, 120)).toBe(1);
    expect(aheadOf(1, 5, 120)).toBe(-1);
  });
});
