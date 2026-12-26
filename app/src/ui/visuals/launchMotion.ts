/**
 * How the opening film moves: its plate turns, is cut and becomes the S of the logo (that is in
 * the frames), while the camera comes nearer, the table lights up and the app takes over. Pure
 * functions of time, from the approved sample (docs/design/m3/render3d/logo.html, `film`).
 */
import { tokens } from '../tokens';

const { launch } = tokens.motion;
const size = tokens.size.launch;

/** The frames in the pack. The last one is the S at rest. */
export const FILM_FRAMES = 71;
/** Where the S touches the table, as a share of its picture. */
const FOOT = 0.405;
/** The S comes slowly at first as it leaves towards the viewer. */
const RUSH = 2.2;

function share(now: number, from: number, takes: number): number {
  'worklet';
  return Math.min(1, Math.max(0, (now - from) / takes));
}

function easeInOut(x: number): number {
  'worklet';
  return x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2;
}

/** Where in the pack the film is, `ms` after it began; it stays on its last frame. */
export function filmPosition(ms: number): number {
  'worklet';
  const frame = Math.min(FILM_FRAMES - 1, Math.max(0, (ms * launch.fps) / 1000));
  return frame / FILM_FRAMES;
}

/** The launch shader's moving uniforms. `leave`: how far the film has made way for the app. */
export function launchScene(ms: number, leave: number, width: number) {
  'worklet';
  const near = easeInOut(share(ms, launch.camera.from, launch.camera.takes));
  const picture = size.from + (size.to - size.from) * near + size.leaving * leave ** RUSH;
  return {
    R: [width, size.stage],
    box: [width / 2, size.stage / 2, picture / 2],
    ground: size.to * FOOT,
    // The splash screen has no table yet.
    mirror: share(ms, 0, launch.mirror),
    glow: 1 - (1 - share(ms, launch.glow.from, launch.glow.takes)) ** 3,
    land: (ms - launch.lands) / 1000,
    sheen: easeInOut(share(ms, launch.lands, launch.sheen)),
    shown: 1 - Math.min(1, leave / launch.logoGone),
  };
}

/** The film's opacity and the size of the app under it, as the film makes way. */
export function handOver(leave: number) {
  'worklet';
  const seen = 1 - (1 - share(leave, launch.appComes, 1 - launch.appComes)) ** 3;
  return { film: 1 - seen, app: launch.appFrom + (1 - launch.appFrom) * seen };
}
