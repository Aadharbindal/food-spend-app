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
  icon: { small: 16, medium: 20, large: 24, stroke: 1.75 },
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
  /** Gyroscope parallax: the largest tilt (degrees) and shift (dp) a hero element follows. */
  parallax: { maxTiltDeg: 8, maxShift: 10 },
} as const;

export const tokens = { color, font, size, space, radius, motion } as const;

export type Tokens = typeof tokens;
export type ColorToken = keyof typeof color;
