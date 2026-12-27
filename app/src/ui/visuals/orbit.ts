/** Where the dishes of `DishOrbit` are: numbers only, so they can be tested without drawing. */
import { tokens } from '../tokens';
import type { LayoutSize } from '../useLayoutSize';

const { full, logo, dish, reach } = tokens.size.orbit;
const { round, far } = tokens.motion.orbit;
/** The logo's share of a stage too low for it at full size. */
const LOGO_SHARE = 0.66;
/** Nothing gets smaller than this, however low the stage. */
const SMALLEST = 0.62;

export type Orbit = {
  logo: number;
  dish: number;
  /** Half the width and half the height of the path (dp). */
  across: number;
  down: number;
};

/** The path and the sizes that fit a stage: round in a high one, flat in the low one while typing. */
export function orbitOf({ width, height }: LayoutSize): Orbit {
  const size = dish * Math.min(1, Math.max(SMALLEST, height / full));
  return {
    logo: Math.min(logo, height * LOGO_SHARE),
    dish: size,
    across: Math.max(0, Math.min(reach, (width - size) / 2 - tokens.space.xs)),
    down: Math.max(0, Math.min(reach, (height - size) / 2)),
  };
}

/** One dish at a moment: from the middle of the stage (dp), and how near it is to the eye. */
export function orbitPlace(orbit: Orbit, start: number, seconds: number) {
  'worklet';
  const angle = 2 * Math.PI * (start + (seconds * 1000) / round);
  const near = (Math.sin(angle) + 1) / 2;
  return {
    x: Math.cos(angle) * orbit.across,
    y: Math.sin(angle) * orbit.down,
    scale: far.size + (1 - far.size) * near,
    light: far.light + (1 - far.light) * near,
    /** Nearer than the logo, so drawn over it where they meet. */
    front: near > 0.5,
  };
}
