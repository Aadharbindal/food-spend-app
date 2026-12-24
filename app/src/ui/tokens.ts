/**
 * The design system's one source of values: colour, type, spacing, radius and motion.
 * Screens and components read these and never write a literal (ESLint bans colour literals
 * everywhere else). Values come from the approved v3 look: docs/design/m3/v3-visual-first.html
 * and docs/design/m3/v3-kit.css.
 *
 * What a colour means: emerald is money kept or an action; red is fees, overspend, warnings or
 * delete. Neither is decoration. `dim` is for shapes only, never for text.
 */

const color = {
  /** App background. */
  ink: '#0A0A0B',
  /** Raised surfaces: cards, rows, inputs. */
  graphite: '#16181B',
  /** Money kept, primary actions. */
  emerald: '#2EE59D',
  /** Fees, overspend, warnings, delete. */
  red: '#FF4D5E',
  /** Primary text. */
  bone: '#F4F4F2',
  /** Secondary text. */
  muted: '#8B8F96',
  /** Shapes only (tracks, dividers, empty bars): fails text contrast on purpose. */
  dim: '#5E636B',
  /** Glass card: top-left gradient stop. */
  glassFrom: 'rgba(255,255,255,0.075)',
  /** Glass card: bottom-right gradient stop. */
  glassTo: 'rgba(255,255,255,0.02)',
  /** Glass card: 1 px border. */
  glassBorder: 'rgba(255,255,255,0.085)',
  /** Primary button and bright gradient stops: the top of the emerald gradient. */
  emeraldLight: '#3BF0A8',
  /** The deep end of emerald gradients (button bottom, chart fill, food bar start). */
  emeraldDeep: '#1FC47F',
  /** The darkest emerald, the far end of the reward tile's gradient. */
  emeraldShade: '#12804F',
  /** Text and icons on an emerald fill. */
  onEmerald: '#04140C',
  /** The top of the danger button's gradient. */
  redLight: '#FF6372',
  /** Red text on a red-tinted surface (warning chips, fee tags). */
  redOnTint: '#FF6B79',
  /** Tax and other neutral money shapes (bar segments, swatches): shapes only, never text. */
  slate: '#6B7079',
  /** Bottom sheet: gradient top and bottom. */
  sheetFrom: '#17181B',
  sheetTo: '#111214',
  /** Sheet grabber handle. */
  grabber: '#3A3D43',
  /** Loading skeleton: the base and the moving highlight. */
  skeleton: '#141518',
  skeletonHighlight: '#202227',
  /** The plain plate drawn when no dish photo fits: centre, rim and outer edge. */
  plate: '#1C1E22',
  plateRim: '#2C2F35',
  plateEdge: '#121316',
  /** Pure black and white: only ever used through `alpha()`, for scrims, shades and sheens. */
  black: '#000000',
  white: '#FFFFFF',
} as const;

/** Geist is bundled in weights 400-800 under one family (app.config.ts, expo-font plugin). */
const font = {
  family: 'Geist',
  weight: {
    regular: '400',
    medium: '500',
    semibold: '600',
    bold: '700',
    extrabold: '800',
  },
  /** Every money value uses tabular figures so columns of amounts line up. */
  tabularNums: ['tabular-nums'],
  /**
   * The largest system font scale a fixed-size surface follows. `tile`: the 124x158 dish card,
   * whose two-line name and amount still fit at 1.5x.
   */
  maxScale: { tile: 1.5 },
} as const;

/** Type scale (dp): font size, line height and letter spacing per role, from v3-kit.css. */
const size = {
  hero: { fontSize: 40, lineHeight: 40, letterSpacing: -1.8 },
  h1: { fontSize: 30, lineHeight: 32, letterSpacing: -1.2 },
  h2: { fontSize: 22, lineHeight: 25, letterSpacing: -0.7 },
  h3: { fontSize: 16, lineHeight: 21, letterSpacing: -0.25 },
  body: { fontSize: 14, lineHeight: 20, letterSpacing: 0 },
  small: { fontSize: 12.5, lineHeight: 18, letterSpacing: 0 },
  caption: { fontSize: 11.5, lineHeight: 16, letterSpacing: 0 },
  /** Uppercase section labels. */
  overline: { fontSize: 11, lineHeight: 14, letterSpacing: 1.4 },
  /** Minimum touch target (WCAG 2.5.8 and Android guidance). */
  touchTarget: 48,
  /** Icon sizes: thin line icons, stroke 1.75. */
  icon: { small: 16, medium: 20, large: 24, hero: 54, stroke: 1.75 },
  /** Component dimensions from the v3 mockups (dp). */
  button: 54,
  chart: { height: 132, line: 2.6, average: 1.4, dot: 5 },
  dishCard: { width: 124, height: 158 },
  heatCell: 22,
  moneyBar: 36,
  /** Swatches in legends. */
  swatch: 10,
  /** Welcome scene: the stage, the plate under the dish, the dish photo and its rim. */
  plateScene: { height: 360, plate: 240, dish: 168, rim: 7 },
  /** Where the orbiting chips run: the ellipse's horizontal and vertical radii. */
  orbit: { x: 104, y: 150 },
  /** Upload-done burst: the stage, the check tile and the floating dish photos. */
  burst: { stage: 200, core: 100, photo: 44, ring: 2 },
  grabber: { width: 40, height: 4 },
  /** Soft glow behind hero visuals: its diameter and blur (off under 3 GiB of RAM). */
  glow: { size: 340, blur: 64 },
  /**
   * Drop shadows (v3 box-shadow): vertical offset and blur (dp) and the shadow colour's opacity.
   * `button` and `burst` are coloured glows, off under 3 GiB of RAM; `dish` lifts the Welcome
   * dish off its plate. Build the style value with `shadow()`.
   */
  shadow: {
    button: { y: 10, blur: 28, opacity: 0.28 },
    dish: { y: 30, blur: 44, opacity: 0.75 },
    burst: { y: 20, blur: 50, opacity: 0.45 },
  },
  /** Hairline borders. */
  hairline: 1,
} as const;

/** Spacing scale (dp). */
const space = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 20,
  xl: 24,
  xxl: 32,
  xxxl: 48,
} as const;

/** Corner radii (dp). */
const radius = {
  /** Small marks: swatches, redaction bars. */
  xs: 6,
  /** Inline chips inside cards, keys. */
  sm: 10,
  /** Icon buttons, thumbnails. */
  md: 14,
  /** Buttons and inputs. */
  lg: 17,
  /** Cards. */
  xl: 20,
  /** Feature tiles, dish cards. */
  xxl: 22,
  /** Bottom sheets (top corners). */
  sheet: 30,
  /** Pills and fully round chips. */
  pill: 999,
} as const;

/**
 * Motion presets. Durations in ms. Easing curves are cubic-Bézier control points for
 * Reanimated's `Easing.bezier(...)`; springs are `withSpring` configs. Every animation also
 * reads useMotionPolicy(): with Reduce motion on it renders its end state instead.
 */
const motion = {
  duration: {
    /** Taps, toggles, press feedback. */
    instant: 120,
    /** Small state changes: chips, banners. */
    fast: 200,
    /** Default enter and exit. */
    base: 350,
    /** Sheets, cards landing. */
    slow: 700,
    /** Numbers counting up, bars growing. */
    count: 1300,
    /** Charts drawing themselves. */
    draw: 2400,
  },
  easing: {
    /** v3 `--ease`: fast out, soft landing. */
    standard: [0.2, 0.8, 0.2, 1],
    /** v3 `--spring` as a curve: a small overshoot, for things that land. */
    overshoot: [0.2, 1.4, 0.4, 1],
  },
  spring: {
    /** Sheets and cards: settles quickly with a hint of bounce. */
    gentle: { damping: 18, stiffness: 180, mass: 1 },
    /** Reward moments: a livelier landing. */
    bouncy: { damping: 12, stiffness: 220, mass: 1 },
  },
  /**
   * Gyroscope parallax: the largest tilt (degrees) and shift (dp) a hero element follows, and the
   * perspective distance (dp) the tilt is seen from (v3 scene CSS `perspective`).
   */
  parallax: { maxTiltDeg: 8, maxShift: 10, perspective: 900 },
  /** Ambient loops (ms per cycle); every one stops under Reduce motion. */
  loop: {
    /** Chips orbiting the plate. */
    orbit: 14000,
    /** The plate's sheen going round. */
    plateSpin: 16000,
    /** The dish floating above the plate. */
    bob: 4500,
    /** Rings rippling out of the upload-done tile. */
    ring: 2400,
    /** Dish photos floating round the upload-done tile. */
    float: 3000,
    /** The pulsing dot on the newest month. */
    pulse: 1800,
    /** Skeleton shimmer and the loading sweep. */
    shimmer: 1500,
    /** Glow breathing. */
    breathe: 6000,
  },
  /** Delays (ms) between items that enter one after another. */
  stagger: { heatDay: 22, barSegment: 200, ring: 800, photo: 600 },
} as const;

export const tokens = { color, font, size, space, radius, motion } as const;

/**
 * A token colour at the given opacity, as an `rgba()` string: the one way to tint with a token
 * (`alpha(tokens.color.emerald, 0.12)` for a chip background). Takes `#rrggbb` tokens only.
 */
export function alpha(hex: string, opacity: number): string {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!match || opacity < 0 || opacity > 1) {
    throw new RangeError(`alpha expects a #rrggbb colour and an opacity from 0 to 1: ${hex}`);
  }
  const [red, green, blue] = match.slice(1).map((part) => parseInt(part, 16));
  return `rgba(${red},${green},${blue},${opacity})`;
}

export type Tokens = typeof tokens;
export type ColorToken = keyof typeof color;

/**
 * A `boxShadow` style value from a shadow token in the given token colour:
 * `shadow('button', tokens.color.emerald)` is `0 10px 28px rgba(46,229,157,0.28)`.
 */
export function shadow(name: keyof typeof size.shadow, hex: string): string {
  const { y, blur, opacity } = size.shadow[name];
  return `0 ${y}px ${blur}px ${alpha(hex, opacity)}`;
}
