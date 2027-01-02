/**
 * The design system's one source of values: colour, type, spacing, radius and motion.
 * Screens and components read these and never write a literal (ESLint bans colour literals
 * everywhere else). Values come from the approved v3 look: docs/design/m3/v3-visual-first.html
 * and docs/design/m3/v3-kit.css.
 *
 * What a colour means: emerald is money kept or an action; red is fees, overspend, warnings or
 * delete. Neither is decoration. `dim` is for shapes only, never for text.
 */

/** Fired clay, a little warm: the logo's plate and the 3D icons. */
const porcelain = '#EDE8DC';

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
  /** A picked filter, the ring of the avatar, the knob of a slider. */
  porcelain,
  /** Secondary text. */
  muted: '#8B8F96',
  /** Body of a long text: calmer than bone over many lines. */
  reading: '#C9CCD1',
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
  /** Text and icons on an emerald fill. */
  onEmerald: '#04140C',
  /** The top of the danger button's gradient. */
  redLight: '#FF6372',
  /** Red text on a red-tinted surface (warning chips, fee tags). */
  redOnTint: '#FF6B79',
  /** The fill of a button that cannot be pressed yet. */
  disabled: '#1C1E21',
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
  /**
   * The sample invoices and the phone they come out of (visuals/paperAtlas.ts): drawings of
   * printed things, not app surfaces.
   */
  paper: {
    page: '#FFFDF8',
    back: '#A9A6A2',
    ink: '#1B1C1E',
    quiet: '#6A6C70',
    faint: '#8D8F92',
    rule: '#D5D2CA',
    ruleSoft: '#E6E3DC',
    redaction: '#0B0B0C',
    phoneRim: '#3B4047',
    phoneBezel: '#08090A',
    phoneScreen: '#17191C',
    phoneRow: '#24272C',
    phoneLine: '#4A4F57',
  },
  /** The spend chart: the bright thread inside the curve, and the marker's gloss and edge. */
  chart: { core: '#C9FFE8', marker: '#7BFFCB', markerEdge: '#14A56B' },
  /** Tax in the bar of what a sum is made of. */
  slate: '#7B838F',
  /**
   * The light behind the plate on Home, close by and further out: the sun at some hours of the day
   * (evenly mixed between them), and the moon.
   */
  daylight: {
    sun: [
      { at: 5, near: '#96FFD6', far: '#1FAA76' },
      { at: 9, near: '#BEFFE4', far: '#2EE59D' },
      { at: 13, near: '#FFFCF4', far: '#E2DCCC' },
      { at: 16, near: '#FFF8EC', far: '#E2D6C4' },
      { at: 18.5, near: '#FFBEB4', far: '#FF4D5E' },
      { at: 20, near: '#FF8282', far: '#BE1E30' },
    ],
    moon: { near: '#E1E2E6', far: '#969CA8' },
  },
  /** The rail of the slip over the plate, from its top edge down. */
  rail: ['#5B6068', '#F6F6F4', '#8B8F96', '#1B1D20'],
  /** A slider's knob, on the side away from the light: its porcelain, its emerald. */
  knob: { shade: '#9C968A', gemEdge: '#0B6B45' },
  /** Calendar days: an empty day, then more and more spent. A heavy day is `red`. */
  heat: { empty: '#121315', low: '#12784D', middle: '#1FAF74' },
  /** Google's sign-in button, in the colours its branding rules fix. */
  google: {
    fill: '#FFFFFF',
    text: '#1F1F1F',
    red: '#EA4335',
    blue: '#4285F4',
    yellow: '#FBBC05',
    green: '#34A853',
  },
  /**
   * How much of a thing shows: under a finger, while it cannot be pressed or is waiting, and one
   * that is not picked (its muted label still over 4.5:1).
   */
  opacity: { pressed: 0.6, paused: 0.5, waiting: 0.7, notPicked: 0.86, faintPlate: 0.42 },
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
   * The largest system font scale a fixed-size surface follows. `tile`: the dish card, whose
   * name and amount still fit at 1.5x, and the labels of the spend chart. `cell`: the day numbers in the calendar.
   */
  maxScale: { tile: 1.5, cell: 1.3 },
  /**
   * From this system font scale on, a row puts its amount under its text, not beside it. Rounded to
   * 32 bits as Android does: its 1.3 setting arrives as 1.29999995, just under 1.3.
   */
  stackFrom: Math.fround(1.3),
} as const;

/**
 * Type scale (dp): font size, line height and letter spacing per role (spec 5.3). No text is under
 * 12, and none has a fractional size.
 */
const size = {
  /** The one big number of a screen. */
  hero: { fontSize: 36, lineHeight: 40, letterSpacing: -1.6 },
  /** The Welcome headline. */
  display: { fontSize: 30, lineHeight: 36, letterSpacing: -1.1 },
  /** A screen's title. */
  h1: { fontSize: 26, lineHeight: 32, letterSpacing: -1 },
  /** Sums, section titles. */
  h2: { fontSize: 19, lineHeight: 24, letterSpacing: -0.6 },
  /** Row titles, buttons. */
  h3: { fontSize: 15, lineHeight: 20, letterSpacing: -0.2 },
  /** Long text to read through: the privacy notice. */
  readingTitle: { fontSize: 20, lineHeight: 26, letterSpacing: -0.4 },
  reading: { fontSize: 16, lineHeight: 26, letterSpacing: 0 },
  /** Anything meant to be read, and what is typed into fields. */
  body: { fontSize: 15, lineHeight: 22, letterSpacing: 0 },
  /** Supporting text, labels under numbers, field errors. */
  small: { fontSize: 13, lineHeight: 18, letterSpacing: 0 },
  /** Dates, chart labels: never needed to complete a task. */
  caption: { fontSize: 12, lineHeight: 16, letterSpacing: 0 },
  /** Uppercase section labels. */
  overline: { fontSize: 12, lineHeight: 16, letterSpacing: 1.4 },
  /** Minimum touch target (WCAG 2.5.8 and Android guidance). */
  touchTarget: 48,
  /** Icon sizes: thin line icons, stroke 1.75. */
  icon: { small: 16, medium: 20, large: 24, hero: 54, stroke: 1.75 },
  /** Component dimensions from the v3 mockups (dp). */
  button: 50,
  field: 50,
  /** The search box on Orders; its touch area reaches `touchTarget`. */
  search: 42,
  checkbox: 26,
  /** One digit of the sign-in code, and how far a complete code's boxes rise. */
  codeBox: {
    height: 62,
    rise: 4,
    digit: { fontSize: 26, lineHeight: 30, letterSpacing: 0 },
  },
  /** The bar that stands where the next digit goes. */
  caret: { width: 2, height: 24 },
  /** The logo as the S of the app's name on Welcome (its height). */
  brand: 28,
  /**
   * When the visual of a sign-in step has room to stay while the keyboard is up: the least height of
   * the window, and the largest text size.
   */
  typingStage: { window: 780, fontScale: 1.15 },
  /**
   * Sign-in: the logo with dishes going round it. The stage's least height, its height while typing,
   * the height everything is at full size from, the logo, a dish near the eye, and how far the dishes go out to the side.
   */
  orbit: { least: 150, typing: 124, full: 300, logo: 150, dish: 76, reach: 142 },
  /** The least height the logo gets over the password step. */
  finishLogo: 72,
  /**
   * The envelope of the code step at its largest, and the stage's least height; while typing it
   * leaves room for a problem and the links under the code.
   */
  envelope: { most: 230, least: 120, typing: 84 },
  /** The line that shows how far the privacy notice has been read. */
  readingLine: 4,
  /**
   * The opening film: its picture as it starts (as wide as the splash screen's, app.config.ts) and
   * once the S stands, how much it grows as it leaves, and the height of what is drawn.
   */
  launch: { from: 220, to: 267, leaving: 347, stage: 560 },
  /** The large tile of a full-screen message, and the badge on its corner. */
  stateTile: { tile: 132, badge: 40 },
  /**
   * The charts with a curve (the price of a plate, a month day by day): the stage, its side margins, where the values run (top to bottom) and the
   * fill ends (base), the curve with its glow, the marker with its halo (radii) and how far the halo
   * breathes, and the width of a month's label.
   */
  chart: {
    height: 156,
    padX: 12,
    top: 26,
    bottom: 112,
    base: 126,
    line: 3.5,
    glow: 8,
    dot: 7.5,
    halo: 14,
    haloSwing: 3,
    label: 60,
    /** The average's line (dash and gap), and the marker's stem. */
    dash: [2, 5],
    stem: 1.5,
  },
  /**
   * The months on Home as stacks of plates: the stage, its side margins, where the stacks stand, how
   * wide a plate is, how far each lies over the one under it, and the most of them in a stack.
   */
  plates: { height: 208, padX: 12, bottom: 180, width: 46, step: 7.6, most: 14 },
  /**
   * The plate of the month on Home at its largest, and how wide its rim is (a share of its radius).
   * The spoon and the fork on it, as shares of its width: how long, how far from its middle, and how
   * much further with text twice as large. Their shadow is in dp.
   */
  budgetPlate: {
    most: 316,
    band: 0.21,
    cutlery: { long: 0.5, off: 0.208, further: 0.12, shadow: { y: 5, blur: 5 } },
  },
  /**
   * The light behind the plate: how wide it is, how far from the plate's middle it stands (a share of
   * its radius), and the stars at night (where in the light, and how large).
   */
  daylight: {
    width: 560,
    off: 0.84,
    star: 1.4,
    stars: [
      [150, 176],
      [206, 162],
      [262, 90],
      [324, 154],
      [372, 84],
      [432, 184],
      [130, 268],
      [452, 278],
    ],
  },
  /**
   * The slip over the plate, a curtain of paper: how long it is, how much of that is over the plate,
   * the room it needs to swing, and its rail. Its words: from the side, and their lines (dp from its
   * top) with their sizes, `tight` as a share of a size. `larger`: how much all of it grows with text twice as large.
   */
  curtain: {
    long: 104,
    shows: 76,
    room: 130,
    rail: 5,
    side: 24,
    title: { fontSize: 20, line: 36 },
    detail: { fontSize: 14, line: 56 },
    tight: -0.02,
    larger: 44,
  },
  /** The laid table of an empty Home: its width at most, its height as a share, the light on it. */
  laidTable: { most: 336, shape: 0.486, shine: 80 },
  /** The amount bars on Insights: how thick, and the least of one. */
  shareBar: { thick: 6, least: 0.03 },
  /** What a sum is made of: the bar, the gap between its parts, the swatches under it. */
  splitBar: { thick: 16, gap: 2, swatch: 10 },
  /** The plates of a week and of a goal: the dish on one, as a share of it. */
  smallPlate: { dish: 0.62 },
  /** An order's photo on Home and a dish's on its order, and the photo an order opens with. */
  thumb: 50,
  orderPhoto: 270,
  /** A top dish, and how far its photo reaches past each edge (a share of the card). */
  dishCard: { width: 156, height: 198, bleed: 0.07 },
  /**
   * A calendar day, how far each level (0 to 4) stands off the page, and the share of that by
   * which its key is also moved up.
   */
  heatCell: { height: 34, lift: [0, 3, 5, 7, 11], rise: 0.35 },
  /**
   * The menu at the bottom of every tab: its bar, the 3D icons in it (the house is wide, so at
   * the others' height it needs more room), the round "+" and how far that
   * stands out of the bar, and the distance to the navigation bar.
   */
  tabBar: { height: 62, icon: 30, house: 36, add: 54, plus: 29, lift: 22, gap: 8 },
  /** The user's initial on the emerald ball: in the menu, on Home, on Account. */
  avatar: {
    tab: { ball: 24, text: { fontSize: 12, lineHeight: 16, letterSpacing: 0 } },
    small: { ball: 36, text: { fontSize: 17, lineHeight: 22, letterSpacing: 0 } },
    large: { ball: 88, text: { fontSize: 39, lineHeight: 46, letterSpacing: -1 } },
    /** The porcelain ring, and the dark gap between it and the ball. */
    ring: 2,
    gap: 2,
  },
  /**
   * The card on Account: its height (more with larger text), its corners, how far into the distance
   * it turns, the logo on it and how much of the logo's left is empty, and the name.
   */
  card: { height: 212, larger: 90, corner: 22, depth: 900, logo: 46, logoEmpty: 12, name: 25 },
  /**
   * The picture of a month: its size in the file (px), how wide it is on the screen, and in the
   * file the plate, the dish on it (a share of the plate) and where each line stands (from the top).
   */
  poster: {
    file: { width: 1080, height: 1350 },
    shown: 296,
    plate: { size: 730, top: 268, dish: 0.64 },
    title: { fontSize: 112, top: 62 },
    about: { fontSize: 54, top: 196 },
    dish: { fontSize: 66, top: 1010 },
    times: { fontSize: 50, top: 1096 },
    brand: { fontSize: 46, top: 1230, logo: 84 },
    side: 60,
  },
  /** The way to it on Account: its height, and the plate on it, whole, with the rest around it. */
  offer: { height: 112, plate: 96 },
  /** A switch, its knob and the gap around that. */
  switch: { width: 54, height: 32, knob: 26, gap: 3 },
  /** The logo on the locked app. */
  lockLogo: 132,
  /** Settings on Account: a glass button, its touch area reaches `touchTarget`, and the 3D gear in it. */
  gear: { button: 42, icon: 23 },
  /** A filter to press; its touch area reaches `touchTarget`. */
  pill: 36,
  /** A month in the picker, and the share of it that the costliest month fills. */
  monthTile: { height: 92, fill: 0.44 },
  /** A slider: its track, its knob, the emerald in the knob and the light around a held one. */
  slider: { track: 10, thumb: 34, gem: 18, halo: 7 },
  /** The budget as it is set: its number is as wide as this at least, and grows. */
  budgetAmount: { fontSize: 32, minWidth: 96 },
  /** The bars of the weekdays on Insights: the highest, and what a day without orders keeps. */
  weekdays: { height: 64, least: 6 },
  /** The emerald light from above on Home and Account. */
  glow: 380,
  /**
   * The kadhai's scene (dp): its size, the least height it gets on a short screen, how far down the bowl's picture starts, that picture's
   * width as a share of the stage's, and the height of the steam above it.
   */
  kadhai: { width: 360, height: 410, least: 180, top: 104, bowl: 1.08, steam: 330 },
  /** How high the fade is that a drawing going on past its stage ends in. */
  stageEnd: 64,
  /**
   * Upload done: the water's height, the least of it on a short screen and its share of the
   * window's, a dish photo, and how far the photos rise over the water.
   */
  successTile: {
    height: 430,
    least: 300,
    share: 0.45,
    /** With something else to tell of too: under `least` the tile and its water get smaller. */
    crowded: { least: 200, share: 0.28 },
    photo: 84,
    overlap: 6,
  },
  /**
   * The paper scenes: the stage's height, the least it gets on a short screen, the most height the
   * papers grow with (a share of the stage's width, so they stay inside its sides), and how close the camera is, and the width (px) one page
   * is drawn at in memory, about its largest size on a phone.
   */
  paper: {
    page: 768,
    redact: { height: 322, least: 160, grow: 1.1, zoom: 1.24 },
    guide: { height: 352, least: 160, grow: 1.1, zoom: 1.27 },
    /** `share`: at most this much of the window's height, as the list is what matters. */
    drop: { height: 266, share: 0.32, grow: 1.1, zoom: 1.42 },
  },
  grabber: { width: 40, height: 4 },
  /**
   * Drop shadows (v3 box-shadow): vertical offset and blur (dp) and the shadow colour's opacity.
   * `button` is a coloured glow, off under 3 GiB of RAM. Build the style value with `shadow()`.
   */
  shadow: {
    button: { y: 10, blur: 28, opacity: 0.28 },
    /** What stands on the page: the menu, a slider's thumb. */
    menu: { y: 14, blur: 34, opacity: 0.75 },
    thumb: { y: 5, blur: 12, opacity: 0.6 },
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
  /** From the side of every screen and sheet to what is on it. */
  screen: 12,
  /** The same for a button with only an icon: its icon, not its larger touch area, is on `screen`. */
  corner: 0,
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
    draw: 1500,
  },
  easing: {
    /** v3 `--ease`: fast out, soft landing. */
    standard: [0.2, 0.8, 0.2, 1],
    /** v3 `--spring` as a curve: a small overshoot, for things that land. */
    overshoot: [0.2, 1.4, 0.4, 1],
  },
  /** What enters starts here: a banner this far up (dp), a calendar day at this size. */
  from: { banner: 14, day: 0.3 },
  /** The size of a button under a finger. */
  pressedScale: 0.98,
  /** A wrong code shakes its boxes once: how far (dp), and how long one beat takes (ms). */
  shake: { by: 8, beat: 60 },
  spring: {
    /** Sheets: quick, and never past its end, which would show a gap under them. */
    gentle: { damping: 30, stiffness: 220, mass: 1 },
  },
  /**
   * Gyroscope parallax: the largest tilt (degrees) that is followed.
   */
  parallax: { maxTiltDeg: 8 },
  /** Ambient loops (ms per cycle); every one stops under Reduce motion. */
  loop: {
    /** Skeleton shimmer and the loading sweep. */
    shimmer: 1500,
  },
  /**
   * The clock of the live visuals (ms): the least time between two drawings (every refresh up to
   * 90 Hz, every other one above; about 30 a second under 3 GiB of RAM), how often it checks that
   * the visual is on screen, and the longest step it takes after a stall.
   */
  clock: { frame: 11, frameLowRam: 30, look: 250, longestStep: 250 },
  /**
   * A turning object's new frame takes over from the last one over `dissolve` (ms), so its shine
   * glides; not when the last one was up for less than `shortest`: a fast spin needs no help.
   */
  frames: { dissolve: 160, shortest: 60 },
  /**
   * The dishes round the logo on Sign in: one round (ms), and the size and the light of one at the
   * far side.
   */
  orbit: { round: 48000, far: { size: 0.7, light: 0.55 } },
  /** The envelope floats: how far (dp), and how fast (radians a second). */
  envelope: { by: 4, pace: 1.6 },
  /**
   * The laid table floats: how far (dp) and how fast (radians a second). A light crosses it `every`
   * so many seconds, and `takes` so many.
   */
  laidTable: { hover: 4, pace: 0.9, every: 5.5, takes: 2.4 },
  /** The hours at which the sun behind the plate rises and sets, and how far (degrees) from its top. */
  daylight: { rises: 5, sets: 20, reach: 58 },
  /**
   * The slip over the plate, in seconds: how long it takes to be drawn across, to be pushed back for
   * the next, and how much later its lower end follows. The air: a gust's pace (radians a second) and
   * strength, the most, the least, and what being drawn stirs up, which `holds` and then `settles`.
   */
  curtain: {
    opens: 2.5,
    leaves: 0.36,
    lag: 0.12,
    air: { pace: 0.55, gust: 0.42, most: 1.5, least: 0.12, drawn: 1.4, holds: 0.3, settles: 0.9 },
  },
  /** The bar where the next digit goes: how long it shows, and how long it does not (ms). */
  caret: 530,
  /**
   * "You're in" stays until the tile's shine has crossed it. The rest is in ms: how long it stays
   * without motion, and the longest the app waits for it.
   */
  signedIn: { still: 1600, longest: 6000 },
  /** The card on Account: the light sways over it, one way and back (seconds), by this much. */
  card: { sway: 9, by: [0.55, 0.28], lean: 4 },
  /** The app asks for the phone's lock again after this long away (ms). */
  lockAfter: 60000,
  /** The kadhai: one turn by itself (ms), and by a drag (dp). */
  kadhai: { turn: 16000, turnDrag: 620 },
  /**
   * The plates on Home fall into place one by one: from how high (dp), over which share of the whole
   * drawing each, and how much later the next month begins. `spring`: how far apart (dp) the plates of
   * a month come for a moment as it is picked.
   */
  /** How much larger a slider's knob is while it is held. */
  knobLift: 0.14,
  plates: { fall: 70, each: 0.3, apart: 0.05, spring: 2.6 },
  /** The chart marker's halo breathes this fast (radians a second). */
  halo: { pace: 2 },
  /**
   * The film the app opens with, in ms from its first frame: how long it waits for its frames before
   * the app opens without it, and how long a ready app waits for them, how fast they run (a second), when the S stands, how long the camera
   * takes to come nearer and from when, and when the film makes way for the app and over how long.
   */
  launch: {
    patience: 900,
    readyPatience: 400,
    /** The longest the finished logo waits for the app's first screen to be built. */
    buildPatience: 600,
    fps: 60,
    lands: 800,
    camera: { from: 450, takes: 550 },
    /** The table begins to mirror. */
    mirror: 260,
    glow: { from: 700, takes: 300 },
    sheen: 460,
    ends: 1100,
    leaves: 300,
    /** The S goes first, gone at this share of it; from this share on the app comes. */
    logoGone: 0.65,
    appComes: 0.35,
    /** What moves in the app begins now, so that it is seen from its start. */
    uncovers: 0.6,
    /** The splash screen shows the film's first frame; it goes over the film this fast. */
    splash: 90,
    /** The size the app grows from as the film makes way. */
    appFrom: 0.955,
  },
  /** The upload-done tile. Times in ms; turns are whole turns of the tile. */
  tile: {
    /** How long the landing waits for the frames before it lands without a spin. */
    patience: 1500,
    /** The landing: its spin, its fade in, and when it touches the water. */
    spin: 1700,
    fade: 620,
    touch: 300,
    /** One turn by a drag (dp). */
    turnDrag: 520,
    /**
     * A flick, per 1/60 s: how fast the tile takes on the finger's speed, the speed it keeps when
     * let go, the pull back to rest, and the speed (turns) that counts as none.
     */
    flick: { grip: 0.4, coast: 0.93, pull: 0.045, slow: 0.06 / 72 },
    /** The resting tile sways (turns) and bobs (a share of the stage's width), over `pace`. */
    sway: { by: 2.4 / 72, pace: 1700 },
    bob: { by: 0.008, pace: 900 },
    /** A sheen crosses the tile: the first one, the time between them and how long one takes. */
    sheen: { first: 900, every: 5500, takes: 1700 },
    /**
     * The dish photos: when the first pops in and each one after it, how far (dp) and how small
     * they start, and how far (degrees) the outer ones lean.
     */
    photos: { first: 750, between: 130, rise: 46, from: 0.7, lean: 5 },
  },
  /** The paper scenes (ms): their loops and the parts of them (poses in visuals/paperScenes.ts). */
  paper: {
    /** Consent: the loop, the pause before the bars are drawn, and the drawing. */
    redact: { cycle: 9000, wait: 1000, draw: 1800 },
    /** How to get invoices: the loop, one step, and when the last step fades out. */
    guide: { cycle: 10600, step: 3400, fade: 10100 },
    /** Upload: one sheet's turn. */
    drop: { sheet: 1750 },
  },
  /** Delays (ms) between items that enter one after another. */
  stagger: { heatDay: 22 },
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
/** The single colours: the drawings' groups are left out. */
export type ColorToken = Exclude<
  keyof typeof color,
  'paper' | 'chart' | 'daylight' | 'rail' | 'knob' | 'heat' | 'google' | 'opacity'
>;

/**
 * A `boxShadow` style value from a shadow token in the given token colour:
 * `shadow('button', tokens.color.emerald)` is `0 10px 28px rgba(46,229,157,0.28)`.
 */
export function shadow(name: keyof typeof size.shadow, hex: string): string {
  const { y, blur, opacity } = size.shadow[name];
  return `0 ${y}px ${blur}px ${alpha(hex, opacity)}`;
}
