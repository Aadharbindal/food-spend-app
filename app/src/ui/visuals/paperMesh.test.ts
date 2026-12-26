import {
  buildMesh,
  paperNormal,
  paperPoint,
  type AtlasCell,
  type Mesh,
  type PaperAtlas,
  type Sheet,
  type View,
} from './paperMesh';

const VIEW: View = { width: 360, height: 300, zoom: 1.24 };
const CELL: AtlasCell = { x: 0, y: 0, width: 100, height: 138 };
const ATLAS: PaperAtlas = {
  sheets: [CELL],
  back: { x: 200, y: 0, width: 4, height: 4 },
  shadow: { x: 210, y: 0, width: 50, height: 50 },
  gloss: { x: 270, y: 0, width: 4, height: 4 },
};
const FLAT: Sheet = { cell: 0, columns: 4, rows: 6, x: 0, y: 0, z: 0 };

/** The four vertices of the mesh's quad number `quad`, in the order drawn. */
function quadVertices(mesh: Mesh, quad: number): number[] {
  return [...new Set(mesh.indices.slice(quad * 6, quad * 6 + 6))].sort((a, b) => a - b);
}

describe('paperPoint', () => {
  it('is a flat upright sheet without any bend', () => {
    expect(paperPoint(FLAT, 0.5, 0.5)).toEqual({ x: 0, y: 0, z: 0 });
    const corner = paperPoint(FLAT, 1, 1);
    expect(corner.x).toBeCloseTo(0.5);
    expect(corner.y).toBeCloseTo(0.69);
    expect(corner.z).toBe(0);
  });

  it('bends lengthways and lifts only the bottom right corner', () => {
    const bent = { ...FLAT, bend: 0.3 };
    expect(paperPoint(bent, 0.5, 1).z).toBeGreaterThan(paperPoint(bent, 0.5, 0.5).z);
    const curled = { ...FLAT, corner: 0.4 };
    expect(paperPoint(curled, 1, 0).z).toBeGreaterThan(0.1);
    for (const [u, v] of [
      [0, 0],
      [0, 1],
      [1, 1],
    ] as const) {
      expect(paperPoint(curled, u, v).z).toBe(0);
    }
  });
});

it('knows which way every bit of the surface faces', () => {
  const sheet = { ...FLAT, bend: 0.3, corner: 0.4, ripple: 0.5, phase: 1 };
  const step = 1e-5;
  for (const [u, v] of [
    [0.2, 0.8],
    [0.5, 0.5],
    [0.9, 0.1],
  ] as const) {
    const [here, across, up] = [
      paperPoint(sheet, u, v),
      paperPoint(sheet, u + step, v),
      paperPoint(sheet, u, v + step),
    ];
    const { x, y, z } = paperNormal(sheet, u, v);
    expect(Math.hypot(x, y, z)).toBeCloseTo(1);
    expect(z).toBeGreaterThan(0);
    // At right angles to both ways along the surface.
    for (const near of [across, up]) {
      const along = x * (near.x - here.x) + y * (near.y - here.y) + z * (near.z - here.z);
      expect(along / step).toBeCloseTo(0, 3);
    }
  }
});

describe('buildMesh', () => {
  it('centres a flat sheet and maps the top of the picture to the top of the sheet', () => {
    const mesh = buildMesh([FLAT], VIEW, ATLAS);
    expect(mesh.positions).toHaveLength(5 * 7);
    expect(mesh.colors).toHaveLength(5 * 7);
    expect(mesh.uvs).toHaveLength(5 * 7);
    expect(mesh.indices).toHaveLength(4 * 6 * 6);
    const xs = mesh.positions.map(({ x }) => x);
    const ys = mesh.positions.map(({ y }) => y);
    expect((Math.min(...xs) + Math.max(...xs)) / 2).toBeCloseTo(VIEW.width / 2);
    expect((Math.min(...ys) + Math.max(...ys)) / 2).toBeCloseTo(VIEW.height / 2);
    expect(mesh.uvs[ys.indexOf(Math.min(...ys))]?.y).toBeCloseTo(CELL.y);
  });

  it('draws the far quads first, whatever order the sheets come in', () => {
    const near = { ...FLAT, z: 0.5, columns: 1, rows: 1 };
    const far = { ...FLAT, z: -0.5, columns: 1, rows: 1 };
    const mesh = buildMesh([near, far], VIEW, ATLAS);
    expect(quadVertices(mesh, 0)).toEqual([4, 5, 6, 7]);
    expect(quadVertices(mesh, 1)).toEqual([0, 1, 2, 3]);
  });

  it('shows blank paper, not the print, on a sheet seen from behind', () => {
    const mesh = buildMesh([{ ...FLAT, turnY: Math.PI }], VIEW, ATLAS);
    for (const index of mesh.indices) {
      expect(mesh.uvs[index]?.x).toBeGreaterThanOrEqual(ATLAS.back.x);
    }
  });

  it('fades every vertex with the sheet and leaves an invisible sheet out', () => {
    const half = buildMesh([{ ...FLAT, alpha: 0.5 }], VIEW, ATLAS);
    expect(half.colors.every((color) => color[3] === 0.5)).toBe(true);
    expect(buildMesh([{ ...FLAT, alpha: 0 }], VIEW, ATLAS).indices).toHaveLength(0);
  });

  it('lights a sheet turned to the lamp more than one turned away', () => {
    const light = (sheet: Sheet) => buildMesh([sheet], VIEW, ATLAS).colors[0]?.[1] ?? NaN;
    expect(light({ ...FLAT, turnX: -0.5 })).toBeGreaterThan(light({ ...FLAT, turnX: 0.9 }));
  });

  it('puts a soft shadow behind the sheet and a gloss over a dark one', () => {
    const plain = buildMesh([FLAT], VIEW, ATLAS).indices.length;
    const shadowed = buildMesh([{ ...FLAT, shadow: true }], VIEW, ATLAS);
    expect(shadowed.indices.length).toBeGreaterThan(plain);
    // The first quad drawn is the shadow's.
    expect(shadowed.uvs[shadowed.indices[0] ?? 0]?.x).toBeGreaterThanOrEqual(ATLAS.shadow.x);
    const glossy = buildMesh([{ ...FLAT, dark: true }], VIEW, ATLAS);
    expect(glossy.indices).toHaveLength(plain * 2);
    expect(glossy.uvs.some(({ x }) => x >= ATLAS.gloss.x)).toBe(true);
  });

  it('can cover just a part of the sheet, on the same surface', () => {
    const sheet = { ...FLAT, bend: 0.3, corner: 0.3 };
    const part = { left: 0.25, top: 0, right: 0.5, bottom: 0.5 };
    const whole = buildMesh([sheet], VIEW, ATLAS);
    const patch = buildMesh([{ ...sheet, part, columns: 1, rows: 1 }], VIEW, ATLAS);
    // Its top left corner is the whole sheet's vertex a quarter of the way along the top.
    expect(patch.positions[0]?.x).toBeCloseTo(whole.positions[1]?.x ?? NaN);
    expect(patch.positions[0]?.y).toBeCloseTo(whole.positions[1]?.y ?? NaN);
    expect(Math.max(...patch.uvs.map(({ x }) => x))).toBeCloseTo(CELL.width * 0.5);
  });
});

it('shapes the gloss like the phone, so its light stops at the rounded corners', () => {
  const { uvs } = buildMesh([{ ...FLAT, dark: true }], VIEW, ATLAS);
  const gloss = uvs.slice(uvs.length / 2);
  const { x, y, width, height } = ATLAS.gloss;
  expect(gloss[0]).toEqual({ x, y });
  expect(gloss.at(-1)).toEqual({ x: x + width, y: y + height });
});
