/**
 * The maths of the 3D paper (spec 5.2): a sheet bent, curled and rippled in space, lit, seen in
 * perspective and turned into one list of triangles for Skia's `drawVertices`. Ported from the
 * approved sample's shaders (`pv` and `pf` in docs/design/m3/render3d/parts.html). No React and
 * no Skia here, so it is unit-tested on its own; every function also runs on the UI thread.
 *
 * All sheets of a scene share one picture (the atlas), so their quads sort together, far to near:
 * a sheet that slides out from behind another, or a corner that curls over its own page, covers
 * what it should without a depth buffer.
 */

type Vec3 = { x: number; y: number; z: number };

/** A rectangle of the atlas, in its pixels. */
export type AtlasCell = { x: number; y: number; width: number; height: number };

export type PaperAtlas = {
  /** The printed pages (and the phone), picked by `Sheet.cell`. */
  sheets: readonly AtlasCell[];
  /** Plain paper: what a sheet shows from behind. */
  back: AtlasCell;
  /** A soft dark blot. */
  shadow: AtlasCell;
  /** Plain white, for the light glancing off a dark sheet. */
  gloss: AtlasCell;
};

export type Sheet = {
  /** Index into the atlas's `sheets`. */
  cell: number;
  /** How finely the sheet is cut: more follows a curl closer, fewer costs less. */
  columns: number;
  rows: number;
  /** The centre, in sheet widths; z is towards the viewer. */
  x: number;
  y: number;
  z: number;
  /** Turns round each axis, in radians. */
  turnX?: number;
  turnY?: number;
  turnZ?: number;
  scale?: number;
  /** Bends the sheet lengthways, like a page that was rolled. */
  bend?: number;
  /** Lifts and rolls the bottom right corner. */
  corner?: number;
  /** The height of a slow ripple, and where in its run it is (radians). */
  ripple?: number;
  phase?: number;
  alpha?: number;
  /** A dark glossy thing (the phone) rather than paper. */
  dark?: boolean;
  shadow?: boolean;
  /** Sorts this sheet as if it were so much nearer: for a patch lying on another sheet. */
  nearer?: number;
  /** Only this part of the page, as shares of it from the top left. */
  part?: { left: number; top: number; right: number; bottom: number };
};

/** The canvas (dp) and how close the camera is. */
export type View = { width: number; height: number; zoom: number };

/** Red, green, blue and opacity, 0 to 1: Skia takes it as it is, which saves a conversion. */
export type MeshColor = [number, number, number, number];

/** Ready for `Skia.MakeVertices`: the colours tint the atlas. */
export type Mesh = {
  positions: { x: number; y: number }[];
  uvs: { x: number; y: number }[];
  colors: MeshColor[];
  indices: number[];
};

/** Height over width of a sheet: A4, near enough. */
export const PAPER_ASPECT = 1.38;
/** The camera: focal length at zoom 1, and its distance from the sheets. */
const FOCAL = 3.4;
const DISTANCE = 4.5;
/** Highlights are worked out from an eye above the camera, as in the sample. */
const EYE_Z = 4;
/** At or below this opacity a sheet is not drawn at all. */
const INVISIBLE = 0.01;
/** Where a shadow falls from its sheet, how much larger and how dark it is, and how it is cut. */
const SHADOW = { x: 0.1, y: -0.13, z: -0.16, scale: 1.22, alpha: 0.62, cells: 4 };

function normalize({ x, y, z }: Vec3): Vec3 {
  'worklet';
  const length = Math.hypot(x, y, z) || 1;
  return { x: x / length, y: y / length, z: z / length };
}

function dot(a: Vec3, b: Vec3): number {
  'worklet';
  return a.x * b.x + a.y * b.y + a.z * b.z;
}

/** The warm lamp up and to the left, and the cool light filling the shade from the right. */
const LAMP = normalize({ x: -0.55, y: 0.85, z: 0.75 });
const FILL = normalize({ x: 0.9, y: -0.1, z: 0.55 });
/** The strip light a phone's glass reflects. */
const STRIP = normalize({ x: -0.5, y: 0.5, z: 0.7 });
/** Red, green and blue of each light, and the light that is everywhere. */
const LIGHT = { lamp: [0.98, 0.946, 0.902], fill: [0.088, 0.12, 0.112], ambient: 0.1 } as const;
/**
 * Tinting can only darken the atlas, so its paper is drawn pure bright and brought back to the
 * paper's real tone here: a page facing the lamp can then still go up to full white.
 */
const PAPER_TONE = 0.964;
/** Paper's own highlight is faint and wide; glass's is bright and tight. */
const SHINE = {
  paper: { power: 18, strength: 0.05, band: 0 },
  glass: { power: 90, strength: 0.55, band: 0.1 },
};

/** A point of the sheet's own surface: u runs left to right, v bottom to top, both 0 to 1. */
export function paperPoint(sheet: Sheet, u: number, v: number): Vec3 {
  'worklet';
  const { bend = 0, corner = 0, ripple = 0, phase = 0 } = sheet;
  const x = u - 0.5;
  const y = (v - 0.5) * PAPER_ASPECT;
  const curl = Math.max(0, u * 0.75 + (1 - v) * 0.75 - 0.98);
  const roll = corner * curl * curl * 0.9;
  return {
    x: x - 0.75 * roll,
    y: y + 0.5 * roll,
    z:
      bend * (y * y * 1.1 - 0.12) +
      corner * curl * curl * 3.2 +
      ripple * Math.sin(v * 5 + u * 1.6 + phase) * 0.05,
  };
}

/** The sheet's rotation, row by row. */
function rotation({ turnX = 0, turnY = 0, turnZ = 0 }: Sheet): [Vec3, Vec3, Vec3] {
  'worklet';
  const a = Math.cos(turnX);
  const b = Math.sin(turnX);
  const c = Math.cos(turnY);
  const d = Math.sin(turnY);
  const e = Math.cos(turnZ);
  const f = Math.sin(turnZ);
  return [
    { x: c * e, y: -c * f, z: d },
    { x: b * d * e + a * f, y: a * e - b * d * f, z: -b * c },
    { x: b * f - a * d * e, y: a * d * f + b * e, z: a * c },
  ];
}

/** 0 to 1, whatever the lights add up to. */
function unit(value: number): number {
  'worklet';
  return value < 0 ? 0 : value > 1 ? 1 : value;
}

/** The sheet's own upward direction at (u, v): the cross product of `paperPoint`'s two slopes. */
export function paperNormal(sheet: Sheet, u: number, v: number): Vec3 {
  'worklet';
  const { bend = 0, corner = 0, ripple = 0, phase = 0 } = sheet;
  const curl = Math.max(0, u * 0.75 + (1 - v) * 0.75 - 0.98);
  // How the roll and the lift of the corner grow along u; along v they shrink as fast.
  const roll = corner * 1.8 * curl * 0.75;
  const lift = corner * 6.4 * curl * 0.75;
  const wave = ripple * Math.cos(v * 5 + u * 1.6 + phase) * 0.05;
  const y = (v - 0.5) * PAPER_ASPECT;
  const across = { x: 1 - 0.75 * roll, y: 0.5 * roll, z: lift + wave * 1.6 };
  const up = {
    x: 0.75 * roll,
    y: PAPER_ASPECT - 0.5 * roll,
    z: bend * 2.2 * y * PAPER_ASPECT - lift + wave * 5,
  };
  return normalize({
    x: across.y * up.z - across.z * up.y,
    y: across.z * up.x - across.x * up.z,
    z: across.x * up.y - across.y * up.x,
  });
}

/** How strongly a surface facing `normal` at `point` mirrors the lights towards the eye. */
function shine(normal: Vec3, point: Vec3, dark: boolean): number {
  'worklet';
  const { power, strength, band } = dark ? SHINE.glass : SHINE.paper;
  const eye = normalize({ x: -point.x, y: -point.y, z: EYE_Z - point.z });
  const half = normalize({ x: LAMP.x + eye.x, y: LAMP.y + eye.y, z: LAMP.z + eye.z });
  const facing = 2 * dot(normal, eye);
  const mirrored = {
    x: facing * normal.x - eye.x,
    y: facing * normal.y - eye.y,
    z: facing * normal.z - eye.z,
  };
  const edge = Math.min(1, Math.abs(dot(mirrored, STRIP) - 0.8) / 0.06);
  const strip = 1 - edge * edge * (3 - 2 * edge);
  return strength * Math.pow(Math.max(0, dot(normal, half)), power) + band * strip;
}

type Quad = { depth: number; corners: [number, number, number, number] };

/** Adds one sheet (or its shadow) to the mesh, and its quads to the list still to be sorted. */
function addSheet(
  mesh: Mesh,
  quads: Quad[],
  sheet: Sheet,
  view: View,
  atlas: PaperAtlas,
  isShadow: boolean,
): void {
  'worklet';
  const { columns, rows, scale = 1, alpha = 1, dark = false, nearer = 0 } = sheet;
  const part = sheet.part ?? { left: 0, top: 0, right: 1, bottom: 1 };
  const face = isShadow ? atlas.shadow : atlas.sheets[sheet.cell];
  if (!face) return;
  const [rowX, rowY, rowZ] = rotation(sheet);
  const focal = (FOCAL * view.zoom * view.height) / 2;
  const first = mesh.positions.length;
  const depths: number[] = [];
  const backs: number[] = [];
  const glints: number[] = [];

  for (let row = 0; row <= rows; row++) {
    for (let column = 0; column <= columns; column++) {
      const u = part.left + ((part.right - part.left) * column) / columns;
      const down = part.top + ((part.bottom - part.top) * row) / rows;
      const here = paperPoint(sheet, u, 1 - down);
      const world = {
        x: dot(rowX, here) * scale + sheet.x,
        y: dot(rowY, here) * scale + sheet.y,
        z: dot(rowZ, here) * scale + sheet.z - DISTANCE,
      };
      mesh.positions.push({
        x: view.width / 2 + (focal * world.x) / -world.z,
        y: view.height / 2 - (focal * world.y) / -world.z,
      });
      mesh.uvs.push({ x: face.x + u * face.width, y: face.y + down * face.height });
      depths.push(world.z + nearer);
      if (isShadow) {
        mesh.colors.push([1, 1, 1, alpha * SHADOW.alpha]);
        continue;
      }

      const own = paperNormal(sheet, u, 1 - down);
      let normal = { x: dot(rowX, own), y: dot(rowY, own), z: dot(rowZ, own) };
      // The camera sits at the origin: a surface facing away from it is seen from behind.
      const behind = dot(normal, world) > 0;
      if (behind) normal = { x: -normal.x, y: -normal.y, z: -normal.z };
      const lamp = Math.max(0, dot(normal, LAMP));
      const fill = Math.max(0, dot(normal, FILL));
      const glint = shine(normal, world, dark);
      const flat = LIGHT.ambient + (dark ? 0 : glint);
      const print = dark ? 1 : PAPER_TONE;
      mesh.colors.push([
        unit(print * (LIGHT.lamp[0] * lamp + LIGHT.fill[0] * fill + flat)),
        unit(print * (LIGHT.lamp[1] * lamp + LIGHT.fill[1] * fill + flat)),
        unit(print * (LIGHT.lamp[2] * lamp + LIGHT.fill[2] * fill + flat)),
        alpha,
      ]);
      backs.push(behind ? 1 : 0);
      glints.push(glint);
    }
  }

  // The page's reverse and the shine on glass are the same points with another bit of the atlas.
  const copyWith = (cell: AtlasCell, colors: MeshColor[]): number => {
    const start = mesh.positions.length;
    colors.forEach((color, index) => {
      mesh.positions.push(mesh.positions[first + index] as { x: number; y: number });
      const { x, y } = mesh.uvs[first + index] as { x: number; y: number };
      mesh.uvs.push({
        x: cell.x + ((x - face.x) / face.width) * cell.width,
        y: cell.y + ((y - face.y) / face.height) * cell.height,
      });
      mesh.colors.push(color);
    });
    return start;
  };
  const reverse =
    !dark && backs.includes(1) ? copyWith(atlas.back, mesh.colors.slice(first)) : first;
  const gloss =
    dark && !isShadow
      ? copyWith(
          atlas.gloss,
          glints.map((glint) => [1, 1, 1, unit(alpha * glint)]),
        )
      : null;

  for (let row = 0; row < rows; row++) {
    for (let column = 0; column < columns; column++) {
      const topLeft = row * (columns + 1) + column;
      const own = [topLeft, topLeft + 1, topLeft + columns + 1, topLeft + columns + 2] as const;
      const depth = own.reduce((sum, index) => sum + (depths[index] as number), 0) / 4;
      const behind = own.reduce((sum, index) => sum + (backs[index] ?? 0), 0) > 2;
      const quadFrom = (start: number): Quad => ({
        depth,
        corners: [start + own[0], start + own[1], start + own[2], start + own[3]],
      });
      quads.push(quadFrom(behind ? reverse : first));
      if (gloss !== null) quads.push(quadFrom(gloss));
    }
  }
}

/** Every sheet of a scene as one mesh, its quads sorted from far to near. */
export function buildMesh(sheets: readonly Sheet[], view: View, atlas: PaperAtlas): Mesh {
  'worklet';
  const mesh: Mesh = { positions: [], uvs: [], colors: [], indices: [] };
  const quads: Quad[] = [];
  for (const sheet of sheets) {
    if ((sheet.alpha ?? 1) <= INVISIBLE) continue;
    if (sheet.shadow) {
      const blot: Sheet = {
        ...sheet,
        x: sheet.x + SHADOW.x,
        y: sheet.y + SHADOW.y,
        z: sheet.z + SHADOW.z,
        scale: (sheet.scale ?? 1) * SHADOW.scale,
        columns: SHADOW.cells,
        rows: SHADOW.cells,
      };
      addSheet(mesh, quads, blot, view, atlas, true);
    }
    addSheet(mesh, quads, sheet, view, atlas, false);
  }
  // The sort is stable, so a gloss stays right on top of its own quad.
  quads.sort((a, b) => a.depth - b.depth);
  for (const { corners } of quads) {
    const [topLeft, topRight, bottomLeft, bottomRight] = corners;
    mesh.indices.push(topLeft, topRight, bottomLeft, topRight, bottomRight, bottomLeft);
  }
  return mesh;
}
