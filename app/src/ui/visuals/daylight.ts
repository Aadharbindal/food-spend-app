/** Where the light behind the plate on Home stands at an hour of the day, and its colours. Pure. */
import { tokens } from '../tokens';

export type Daylight = {
  /** Degrees round the plate, clockwise from its top. */
  angle: number;
  /** Its colour close by and further out, as `#rrggbb`. */
  near: string;
  far: string;
  night: boolean;
};

const { sun, moon } = tokens.color.daylight;
const { rises, sets, reach } = tokens.motion.daylight;

/** `hour`: 0 to 24, with minutes as a fraction. The moon takes over from the sun at `sets`. */
export function daylight(hour: number): Daylight {
  const night = hour >= sets || hour < rises;
  const passed = night ? (hour - sets + 24) % 24 : hour - rises;
  const lasts = night ? 24 - sets + rises : sets - rises;
  return {
    angle: -reach + (passed / lasts) * 2 * reach,
    ...(night ? moon : sunAt(hour)),
    night,
  };
}

/** Where the light stands, from the middle of a plate of this radius. */
export function lightAt({ angle }: Pick<Daylight, 'angle'>, radius: number) {
  const turned = (angle * Math.PI) / 180;
  const off = radius * tokens.size.daylight.off;
  return { x: off * Math.sin(turned), y: -off * Math.cos(turned) };
}

function sunAt(hour: number): { near: string; far: string } {
  const next = Math.max(
    1,
    sun.findIndex(({ at }) => at >= hour),
  );
  const [from, to] = [sun[next - 1], sun[next]];
  if (from === undefined || to === undefined) return sun[0];
  const way = (hour - from.at) / (to.at - from.at);
  return { near: between(from.near, to.near, way), far: between(from.far, to.far, way) };
}

/** A colour part of the way from one to another. */
function between(from: string, to: string, way: number): string {
  const channel = (hex: string, index: number) =>
    parseInt(hex.slice(1 + 2 * index, 3 + 2 * index), 16);
  const mixed = [0, 1, 2].map((index) => {
    const start = channel(from, index);
    return Math.round(start + (channel(to, index) - start) * way);
  });
  return `#${mixed.map((value) => value.toString(16).padStart(2, '0')).join('')}`;
}
