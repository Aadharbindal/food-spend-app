/**
 * The four paper scenes (spec 5.2): where every sheet is at a given moment. Pure functions of
 * time, so they run on the UI thread and are unit-tested without drawing. The poses are the
 * approved sample's (docs/design/m3/render3d/parts.html, "live 3D").
 */
import { tokens } from '../tokens';
import type { Sheet } from './paperMesh';

export type PaperScene = 'redact' | 'stack' | 'guide' | 'drop';

/** One moment of a scene, in plain numbers. */
export type PaperMoment = {
  /** `redact`: the share blacked out. `guide`: seconds into the film. `drop`: sheets gone. */
  at: number;
  /** The clock, for the gentle sway of every scene. */
  seconds: number;
  /** `drop`: how many sheets the pile starts with; `Infinity` for one that never runs out. */
  total: number;
};

/** Which picture of the atlas a sheet shows, per scene (the order `paperAtlas` draws them in). */
export const CELLS = {
  redact: { page: 0, redacted: 1 },
  /** Three different invoices, for `stack` and `drop`. */
  invoices: 3,
  guide: { phone: 0, phoneChosen: 1, invoice: 2 },
} as const;

/** The black bars over the personal lines, as shares of the page: left, top, width, height. */
export const REDACTIONS = [
  { left: 62 / 1024, top: 362 / 1413, width: 260 / 1024, height: 45 / 1413 },
  { left: 62 / 1024, top: 414 / 1413, width: 470 / 1024, height: 45 / 1413 },
  { left: 62 / 1024, top: 466 / 1413, width: 250 / 1024, height: 45 / 1413 },
] as const;

const { paper } = tokens.motion;
const GUIDE_STEPS = 3;
/** Sheets of a pile that are drawn at once. */
const PILE = 5;

function clamp(value: number, low: number, high: number): number {
  'worklet';
  return Math.max(low, Math.min(high, value));
}

/** Eases 0 to 1, gently at both ends. */
function ease(value: number): number {
  'worklet';
  const x = clamp(value, 0, 1);
  return x * x * (3 - 2 * x);
}

function mix(from: number, to: number, share: number): number {
  'worklet';
  return from + (to - from) * share;
}

/** How far the bars are drawn after `seconds`, 0 to 1: a pause, the drawing, a rest, again. */
export function redactShare(seconds: number): number {
  'worklet';
  const { cycle, wait, draw } = paper.redact;
  return ease((((seconds * 1000) % cycle) - wait) / draw);
}

/** Consent: one invoice, its personal lines covered up to `share`. */
export function redactScene(seconds: number, share: number): Sheet[] {
  'worklet';
  const page: Sheet = {
    cell: CELLS.redact.page,
    columns: 11,
    rows: 15,
    x: 0,
    y: -0.06,
    z: 0.55,
    turnX: -0.52,
    turnY: -0.36 + 0.1 * Math.sin(seconds * 0.6),
    turnZ: 0.16,
    scale: 1.12,
    bend: 0.26,
    corner: 0.34 + 0.05 * Math.sin(seconds * 0.9),
    ripple: 0.35,
    phase: seconds * 0.5,
  };
  const sheets = [page];
  REDACTIONS.forEach(({ left, top, width, height }, index) => {
    const drawn = clamp(share * REDACTIONS.length - index, 0, 1);
    if (drawn === 0) return;
    sheets.push({
      ...page,
      cell: CELLS.redact.redacted,
      columns: 4,
      rows: 1,
      nearer: 0.1,
      part: { left, top, right: left + width * drawn, bottom: top + height },
    });
  });
  return sheets;
}

/** Sign in: three invoices floating in a fan. */
export function stackScene(seconds: number): Sheet[] {
  'worklet';
  const poses = [
    { x: -0.6, y: 0.06, z: -0.5, turnY: 0.34, turnZ: 0.3, cell: 2 },
    { x: 0.6, y: 0.02, z: -0.32, turnY: -0.4, turnZ: -0.26, cell: 1 },
    { x: 0, y: -0.02, z: 0.18, turnY: -0.12, turnZ: 0.05, cell: 0 },
  ];
  return poses.map((pose, index) => ({
    ...pose,
    columns: 9,
    rows: 12,
    y: pose.y + 0.045 * Math.sin(seconds * 0.8 + index * 2),
    turnX: -0.3 + 0.05 * Math.sin(seconds * 0.6 + index),
    turnY: pose.turnY + 0.09 * Math.sin(seconds * 0.5 + index * 1.7),
    scale: 0.8,
    bend: 0.24,
    corner: 0.3,
    ripple: 0.5,
    phase: seconds * 0.7 + index,
    shadow: index > 0,
  }));
}

/** The last moment (seconds) of a guide step, just before the next one starts moving. */
export function guideEnd(step: number): number {
  'worklet';
  const last = GUIDE_STEPS - 1;
  const end = step >= last ? paper.guide.fade : (step + 1) * paper.guide.step;
  return (end - 100) / 1000;
}

/** Where in the guide's film to be: looping by itself, or playing `step` once and holding. */
export function guideSeconds(step: number | undefined, elapsed: number): number {
  'worklet';
  if (step === undefined) return elapsed % (paper.guide.cycle / 1000);
  const chosen = clamp(Math.round(step), 0, GUIDE_STEPS - 1);
  return Math.min((chosen * paper.guide.step) / 1000 + elapsed, guideEnd(chosen));
}

/**
 * How to get invoices: a phone shows its orders, an order is chosen, its invoice slides out and
 * comes forward as the phone fades. `film` is the place in that story, `seconds` drives the sway.
 */
export function guideScene(film: number, seconds: number): Sheet[] {
  'worklet';
  const appear = ease(film / 0.8);
  const chosen = ease((film - 1) / 0.5);
  const out = ease((film - 3.6) / 1.5);
  const share = ease((film - 7) / 1.4);
  const end = 1 - ease((film - paper.guide.fade / 1000) / 0.5);
  const phoneX = mix(0, -0.42, out) - share * 0.9;
  return [
    {
      cell: chosen > 0.5 ? CELLS.guide.phoneChosen : CELLS.guide.phone,
      columns: 8,
      rows: 10,
      dark: true,
      x: phoneX,
      y: -0.02 + 0.03 * Math.sin(seconds),
      z: 0.15 - 0.5 * share,
      turnX: -0.22,
      turnY: mix(-0.34, 0.42, out) + 0.05 * Math.sin(seconds * 0.7),
      turnZ: 0.05,
      scale: 0.98,
      alpha: appear * (1 - share * 0.9) * end,
    },
    {
      cell: CELLS.guide.invoice,
      columns: 11,
      rows: 15,
      x: mix(phoneX, 0.36, out) - 0.36 * share,
      y: mix(-0.05, -0.02, out),
      z: mix(-0.05, 0.45, out) + 0.15 * share,
      turnX: -0.24,
      turnY: mix(0.1, -0.4, out) * (1 - share * 0.6),
      turnZ: mix(0, -0.13, out) * (1 - share),
      scale: mix(0.45, 0.9, out) * (1 + 0.08 * share),
      bend: 0.2 + 0.25 * out * (1 - share * 0.5),
      corner: 0.36 * out,
      ripple: 0.5,
      phase: seconds * 0.8,
      alpha: Math.min(1, out * 4) * end,
    },
  ];
}

/** How many sheets of an endless pile have gone after `seconds`: it drops them at a steady pace. */
export function sheetsGone(seconds: number): number {
  'worklet';
  return (seconds * 1000) / paper.drop.sheet;
}

/** Upload: a pile of `total` sheets, of which `gone` have dropped (2.5: the third is falling). */
export function dropScene(gone: number, seconds: number, total: number): Sheet[] {
  'worklet';
  const sheets: Sheet[] = [];
  for (let index = Math.min(total, Math.floor(gone) + PILE) - 1; index >= 0; index--) {
    if (gone - index >= 1) break;
    const fall = ease((gone - index) / 0.95);
    const queue = Math.max(0, index - gone);
    const waiting = Math.min(1, queue);
    const side = index % 2 === 0 ? -1 : 1;
    sheets.push({
      cell: index % CELLS.invoices,
      columns: 8,
      rows: 11,
      x: mix(side * 0.1 * Math.min(queue, 1.6), 0, fall),
      y: mix(0.2 + queue * 0.05, -1.6, fall * fall),
      z: mix(0.25 - queue * 0.42, 0.35, fall),
      turnX: mix(-0.62 + 0.04 * Math.sin(seconds + index), -0.05, fall),
      turnY: mix(side * -0.22 * waiting, 0, fall),
      turnZ: mix((side < 0 ? 0.08 : -0.1) * waiting, 0, fall),
      scale: 0.74,
      bend: mix(0.24, 0.05, fall),
      corner: 0.3 * (1 - fall),
      ripple: 0.5,
      phase: seconds + index,
      // The falling sheet is in front of the whole pile, however the next one curls towards us.
      nearer: gone > index ? 1 : 0,
      // On an endless pile a new sheet joins at the back for every one that goes: softly.
      alpha: total === Infinity ? Math.min(1, PILE - 1 - queue) : 1,
    });
  }
  return sheets;
}

/** Every sheet of a scene at one moment. */
export function sheetsAt(scene: PaperScene, { at, seconds, total }: PaperMoment): Sheet[] {
  'worklet';
  switch (scene) {
    case 'redact':
      return redactScene(seconds, at);
    case 'stack':
      return stackScene(seconds);
    case 'guide':
      return guideScene(at, seconds);
    case 'drop':
      return dropScene(at, seconds, total);
  }
}
