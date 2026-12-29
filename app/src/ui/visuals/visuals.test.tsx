/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
import { Gyroscope } from 'expo-sensors';
import type { ReactElement } from 'react';
import {
  Dimensions,
  PanResponder,
  StyleSheet,
  type PanResponderCallbacks,
  type ViewStyle,
} from 'react-native';
import { getAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import type { MotionPolicy } from '../motion/useMotionPolicy';
import { GLASS, GradientFill } from '../primitives/GradientFill';
import { alpha, tokens } from '../tokens';
import { BudgetPlate } from './BudgetPlate';
import { DishRail } from './DishRail';
import { Heatmap } from './Heatmap';
import { InvoicePaper } from './InvoicePaper';
import { Kadhai3D } from './Kadhai3D';
import { LaidTable } from './LaidTable';
import { PlainPlate } from './PlainPlate';
import { RunChart } from './RunChart';
import { SpendChart } from './SpendChart';
import { SpendPlates } from './SpendPlates';
import { daylight } from './daylight';
import { SlipCurtain } from './SlipCurtain';
import { SuccessTile } from './SuccessTile';

/** What `useImage` gives: nothing, unless a test needs a picture. */
let mockImage: { width: () => number; height: () => number } | null = null;
jest.mock('@shopify/react-native-skia', () => ({
  ...jest.requireActual<{ skiaMock: () => object }>('../testing/skiaMock').skiaMock(),
  useImage: () => mockImage,
}));
jest.mock('react-native-reanimated', () => ({
  ...jest.requireActual<object>('react-native-reanimated'),
  __esModule: true, // or its default export is lost
  measure: () => null, // no native views to measure here
}));
jest.mock('expo-router', () => ({ useIsFocused: () => true }));
// The packs and their decoding thread have their own tests (useFramePlayer.test.tsx).
jest.mock('./bundledBytes', () => ({ bundledBytes: () => new Promise(() => undefined) }));

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('../motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

const noop = () => undefined;
const PHOTO = { uri: 'test://dish.webp' };
const MONTHS = [
  { month: '2026-10', total: 650000 },
  { month: '2026-11', total: 608800 },
  { month: '2026-12', total: 718400 },
];
const HEAT = [
  { day: 1, total: 24800 },
  { day: 2, total: 0 },
  { day: 3, total: 96000 },
];

beforeEach(() => {
  Object.assign(mockPolicy, { reduced: false, lowRam: false, gyro: false });
  mockImage = null;
});

type HostNode = { type: string; props: Record<string, unknown>; children: unknown[] | null };

/** Every drawn (Skia) or native node of a type in what is rendered; Skia nodes have no IDs. */
function nodes(type: string, tree: unknown = screen.toJSON()): HostNode[] {
  if (tree === null || typeof tree !== 'object') return [];
  if (Array.isArray(tree)) return tree.flatMap((child) => nodes(type, child));
  const node = tree as HostNode;
  return [...(node.type === type ? [node] : []), ...nodes(type, node.children ?? [])];
}

// Reanimated's Jest build takes the rendered element; its published type is the web stub's.
const animatedStyleOf = getAnimatedStyle as unknown as (element: unknown) => ViewStyle;

function byTestId(testID: string) {
  return screen.getByTestId(testID, { includeHiddenElements: true });
}
function styleOf(testID: string): ViewStyle {
  const element = byTestId(testID);
  return { ...StyleSheet.flatten(element.props.style), ...animatedStyleOf(element) };
}

/** Renders a visual and gives the view that draws it a size, as the phone does. */
async function show(element: ReactElement, testID: string, width = 360) {
  const view = await render(element);
  await lay(testID, width);
  return view;
}
/** Reanimated works values out on the next frame. */
const nextFrame = () => act(async () => void (await new Promise((done) => setTimeout(done, 40))));

async function lay(testID: string, width = 360) {
  // Called directly: fireEvent skips a view that does not claim a touch at its start.
  const { onLayout } = byTestId(testID).props;
  await act(async () => onLayout({ nativeEvent: { layout: { x: 0, y: 0, width, height: 300 } } }));
}

/** Lays a finger on a view at `x`; `release` lifts it. */
async function touch(testID: string, x: number) {
  const { props } = byTestId(testID);
  await act(async () => props.onTouchStart({ nativeEvent: { locationX: x } }));
  return { release: () => act(async () => props.onTouchEnd()) };
}

describe('a change of the screen while the app is open', () => {
  const window = Dimensions.get('window');
  const setDensity = (scale: number) =>
    act(async () => Dimensions.set({ window: { ...window, scale } }));
  afterEach(() => setDensity(window.scale));

  it.each([
    ['the chart', <SpendChart key="" months={MONTHS} average={null} />, 'spend-chart'],
    [
      'the plates',
      <SpendPlates key="" months={MONTHS} average={1} picked={0} onScrub={noop} onPick={noop} />,
      'spend-plates',
    ],
    ['the kadhai', <Kadhai3D key="" />, 'kadhai-3d'],
    ['the paper', <InvoicePaper key="" scene="drop" />, 'invoice-paper-drop'],
    ['the tile', <SuccessTile key="" images={[]} playKey={1} />, 'success-stage'],
  ])('%s makes up for the density Skia goes on drawing by', async (_, visual, testID) => {
    await show(visual, testID);
    // The first group in a canvas is the one around the whole drawing.
    const zoom = () => nodes('skGroup')[0]?.props.transform;
    expect(zoom()).toEqual([{ scale: 1 }]);
    await setDensity(window.scale * 0.875);
    expect(zoom()).toEqual([{ scale: 0.875 }]);
  });
});

describe('GradientFill', () => {
  it('is drawn by the system at once, so text on a photo never waits for its shade', async () => {
    await render(<GradientFill colors={['red', 'blue']} positions={[0.42, 0.92]} />);
    expect(styleOf('gradient-fill').backgroundImage).toBe(
      'linear-gradient(to bottom, red 42%, blue 92%)',
    );
    expect(nodes('skGroup')).toHaveLength(0);
  });

  it('spreads its colours evenly when it is not told where they sit', async () => {
    await render(<GradientFill colors={['red', 'blue']} direction={GLASS} />);
    expect(styleOf('gradient-fill').backgroundImage).toBe('linear-gradient(160deg, red, blue)');
  });
});

describe('the lower end of a stage', () => {
  /** The rectangle that fades into the ink, if there is one. */
  const fade = () => nodes('skRect').at(-1)?.props;

  it.each([300, 120])('fades out what goes on past it, %s dp high', async (height) => {
    await render(<InvoicePaper scene="drop" />);
    const { onLayout } = byTestId('invoice-paper-drop').props;
    const layout = { x: 0, y: 0, width: 360, height };
    await act(async () => onLayout({ nativeEvent: { layout } }));
    const { y, height: high, width } = fade() as { y: number; height: number; width: number };
    expect(width).toBe(360);
    expect(y).toBeGreaterThanOrEqual(height / 2);
    expect(y + high).toBeGreaterThan(height);
    const { colors } = nodes('skLinearGradient').at(-1)?.props as { colors: string[] };
    expect(colors[0]).toBe(alpha(tokens.color.ink, 0));
    expect(colors.at(-1)).toBe(alpha(tokens.color.ink, 1));
  });

  it('makes the tile and its water smaller on a stage that is too low for the tile', async () => {
    await render(<SuccessTile images={[]} playKey={1} height={225} />);
    const { onLayout } = screen.getByRole('image').props;
    const layout = { x: 0, y: 0, width: 360, height: 225 };
    await act(async () => onLayout({ nativeEvent: { layout } }));
    // Three quarters of the least, in the middle.
    expect(nodes('skGroup')[1]?.props.transform).toEqual([{ translateX: 45 }, { scale: 0.75 }]);
    await nextFrame();
    const { uniforms } = nodes('skShader')[0]?.props as { uniforms: SharedValue<{ R: number[] }> };
    expect(uniforms.value.R).toEqual([360, 300]);
  });

  it('is there for the water too, and not for papers that stay inside', async () => {
    const tile = await render(<SuccessTile images={[]} playKey={1} height={356} />);
    const { onLayout } = screen.getByRole('image').props;
    const layout = { x: 0, y: 0, width: 360, height: 356 };
    await act(async () => onLayout({ nativeEvent: { layout } }));
    expect(fade()).toMatchObject({ y: 356 - tokens.size.stageEnd, width: 360 });
    await tile.unmount();
    await show(<InvoicePaper scene="redact" />, 'invoice-paper-redact');
    expect(fade()).toBeUndefined();
  });
});

describe('SpendPlates', () => {
  const props = {
    months: MONTHS,
    average: 583133,
    picked: 2,
    onScrub: jest.fn(),
    onPick: jest.fn(),
  };
  beforeEach(() => jest.clearAllMocks());

  it('names every month, says which is picked, and shows what each cost', async () => {
    await show(<SpendPlates {...props} />, 'spend-plates');
    const plates = byTestId('spend-plates');
    expect(plates.props.accessibilityLabel).toBe(
      'Spending by month: Oct ₹6,500, Nov ₹6,088, Dec ₹7,184. Average ₹5,831.',
    );
    expect(plates.props.accessibilityValue.text).toBe('Dec, ₹7,184');
    expect(screen.getByText('₹7.2k')).toBeOnTheScreen();
  });

  it('picks the month tapped', async () => {
    await show(<SpendPlates {...props} />, 'spend-plates');
    await fireEvent.press(byTestId('spend-plates'), { nativeEvent: { locationX: 40 } });
    expect(props.onPick).toHaveBeenCalledWith(0);
  });

  it('steps through the months with a screen reader, stopping at the ends', async () => {
    await show(<SpendPlates {...props} />, 'spend-plates');
    const step = (actionName: string) =>
      act(async () =>
        byTestId('spend-plates').props.onAccessibilityAction({ nativeEvent: { actionName } }),
      );
    await step('decrement');
    expect(props.onPick).toHaveBeenLastCalledWith(1);
    await step('increment');
    expect(props.onPick).toHaveBeenLastCalledWith(2);
  });

  it('passes over the months under a sliding finger, and picks the last of them', async () => {
    let finger: PanResponderCallbacks = {};
    const create = jest.spyOn(PanResponder, 'create').mockImplementation((given) => {
      finger = given;
      return { panHandlers: { testID: 'drag-area' } } as unknown as ReturnType<
        typeof PanResponder.create
      >;
    });
    await show(<SpendPlates {...props} />, 'spend-plates');
    // A drag is heard only around the press that has the touch.
    expect(within(byTestId('drag-area')).getByTestId('spend-plates')).toBeOnTheScreen();
    type Touch = Parameters<NonNullable<PanResponderCallbacks['onPanResponderMove']>>;
    const at = (locationX: number) =>
      [{ nativeEvent: { locationX } }, { dx: 0, dy: 0 }] as unknown as Touch;
    await act(async () => finger.onPanResponderMove?.(...at(180)));
    await act(async () => finger.onPanResponderMove?.(...at(40)));
    expect(props.onScrub.mock.calls).toEqual([[1], [0]]);
    expect(props.onPick).not.toHaveBeenCalled();
    await act(async () => finger.onPanResponderRelease?.(...at(40)));
    expect(props.onScrub).toHaveBeenLastCalledWith(null);
    expect(props.onPick).toHaveBeenCalledWith(0);
    create.mockRestore();
  });

  it('says what a plate is worth, and lights every month when none is picked', async () => {
    mockPolicy.reduced = true;
    await show(<SpendPlates {...props} average={null} picked={null} />, 'spend-plates');
    expect(byTestId('spend-plates').props.accessibilityValue.text).toBe('All months');
    expect(screen.getByText('One plate is ₹500')).toBeOnTheScreen();
  });

  it('stacks a plate for every ₹500, the picked month in emerald', async () => {
    mockPolicy.reduced = true;
    mockImage = { width: () => 192, height: () => 68 };
    await show(<SpendPlates {...props} />, 'spend-plates');
    const stacks = nodes('skAtlas');
    expect(stacks.map((stack) => (stack.props.sprites as unknown[]).length)).toEqual([
      13, 13, 12, 12, 14, 14,
    ]);
  });
});

describe('RunChart', () => {
  it('reports the day under the finger, never one that has not come', async () => {
    const onScrub = jest.fn();
    await show(
      <RunChart
        now={[0, 100, 200]}
        before={[50, 60, 70, 80]}
        heading={300}
        days={5}
        label="By day"
        onScrub={onScrub}
      />,
      'run-chart',
    );
    expect(screen.getByRole('image', { name: 'By day' })).toBeOnTheScreen();
    const { release } = await touch('run-chart', 100);
    expect(onScrub).toHaveBeenLastCalledWith(1);
    await release();
    expect(onScrub).toHaveBeenLastCalledWith(null);
    await touch('run-chart', 350);
    expect(onScrub).toHaveBeenLastCalledWith(2);
  });
});

describe('SpendChart', () => {
  it('names every month and the average in whole rupees for screen readers', async () => {
    await show(<SpendChart months={MONTHS} average={583133} />, 'spend-chart');
    expect(byTestId('spend-chart').props.accessibilityLabel).toBe(
      'Spending by month: Oct ₹6,500, Nov ₹6,088, Dec ₹7,184. Average ₹5,831.',
    );
    expect(screen.getByText('Average ₹5,831')).toBeOnTheScreen();
  });

  it('keeps the first and last month and the average on the screen margins', async () => {
    await show(<SpendChart months={MONTHS} average={583133} />, 'spend-chart');
    const styleOf = (text: string) => StyleSheet.flatten(screen.getByText(text).props.style);
    const margin = tokens.space.screen;
    expect(styleOf('Oct')).toMatchObject({ left: margin, textAlign: 'left' });
    expect(styleOf('Dec')).toMatchObject({ right: margin, textAlign: 'right' });
    expect(styleOf('Average ₹5,831')).toMatchObject({ left: margin });
  });

  it('reports the month under the finger and returns to the newest one', async () => {
    const onScrub = jest.fn();
    await show(<SpendChart months={MONTHS} average={null} onScrub={onScrub} />, 'spend-chart');
    const { release } = await touch('spend-chart', 35);
    expect(onScrub).toHaveBeenLastCalledWith(0);
    expect(byTestId('spend-chart').props.accessibilityValue.text).toBe('Oct, ₹6,500');
    await release();
    expect(onScrub).toHaveBeenLastCalledWith(null);
    expect(byTestId('spend-chart').props.accessibilityValue.text).toBe('Dec, ₹7,184');
  });

  it('steps through the months with a screen reader, stopping at the ends', async () => {
    const onScrub = jest.fn();
    await show(<SpendChart months={MONTHS} average={null} onScrub={onScrub} />, 'spend-chart');
    const step = (actionName: string) =>
      act(async () =>
        byTestId('spend-chart').props.onAccessibilityAction({ nativeEvent: { actionName } }),
      );
    await step('decrement');
    expect(onScrub).toHaveBeenLastCalledWith(1);
    await step('increment');
    await step('increment');
    expect(onScrub).toHaveBeenLastCalledWith(2);
  });

  it('is fully drawn at once under Reduce motion, and glows only with enough RAM', async () => {
    mockPolicy.reduced = true;
    const chart = <SpendChart months={MONTHS} average={null} />;
    const { unmount } = await show(chart, 'spend-chart');
    const clip = nodes('skGroup').find(({ props }) => props.clip)?.props.clip;
    expect((clip as SharedValue<object>).value).toMatchObject({ width: 360 });
    expect(nodes('skBlurMaskFilter')).toHaveLength(1);
    await unmount();
    mockPolicy.lowRam = true;
    await show(chart, 'spend-chart');
    expect(nodes('skBlurMaskFilter')).toHaveLength(0);
  });

  it('draws nothing but its label without any months', async () => {
    await show(<SpendChart months={[]} average={null} />, 'spend-chart');
    expect(nodes('skPath')).toHaveLength(0);
  });
});

describe('Heatmap', () => {
  it('raises the days by what was spent, all in place at once under Reduce motion', async () => {
    mockPolicy.reduced = true;
    await render(<Heatmap heat={HEAT} heavyAbove={60000} month="2026-12" today={3} />);
    const lift = (day: number) => {
      const { opacity, transform } = styleOf(`heat-day-${day}`);
      const [move, zoom] = transform as [{ translateY: number }, { scale: number }];
      expect([opacity, zoom.scale]).toEqual([1, 1]);
      return -move.translateY;
    };
    expect(lift(2)).toBeCloseTo(0);
    expect(lift(1)).toBeGreaterThan(0);
    expect(lift(3)).toBeGreaterThan(lift(1));
    expect(styleOf('heat-day-3').outlineColor).toBe(tokens.color.bone);
    expect(styleOf('heat-day-2').outlineColor).toBeUndefined();
  });

  it('sums the month up for screen readers', async () => {
    const { rerender } = await render(<Heatmap heat={HEAT} heavyAbove={60000} />);
    expect(
      screen.getByLabelText('Order days: 2 days with orders, 1 heavy. Heaviest day the 3rd, ₹960.'),
    ).toBeOnTheScreen();
    await rerender(<Heatmap heat={[{ day: 1, total: 0 }]} heavyAbove={60000} />);
    expect(screen.getByLabelText('Order days: no orders this month yet.')).toBeOnTheScreen();
  });
});

describe('DishRail', () => {
  const dish = (name: string, totalPaise: number) => ({
    name,
    totalPaise,
    category: null,
    onPress: jest.fn(),
  });

  it('ranks its cards, and shows a plain plate when no photo fits', async () => {
    await render(
      <DishRail dishes={[dish('Biryani', 194000), dish('Kitchen 42 Special', 31200)]} />,
    );
    expect(screen.getByLabelText('Number 1, Biryani, ₹1,940')).toBeOnTheScreen();
    expect(screen.getByLabelText('Number 2, Kitchen 42 Special, ₹312')).toBeOnTheScreen();
    expect(screen.getAllByTestId('plain-plate', { includeHiddenElements: true })).toHaveLength(2);
    expect(screen.queryByTestId('photo', { includeHiddenElements: true })).toBeNull();
  });

  it('draws the plain plate as round views, once it knows its size', async () => {
    await render(<PlainPlate />);
    const plate = screen.getByTestId('plain-plate');
    expect(plate.children).toHaveLength(0);
    await fireEvent(plate, 'layout', { nativeEvent: { layout: { width: 58, height: 80 } } });
    const [disc] = screen.getByTestId('plain-plate').children;
    if (disc === undefined || typeof disc === 'string') throw new Error('no plate');
    expect(StyleSheet.flatten(disc.props.style)).toMatchObject({ width: 58, height: 58 });
  });

  it('listens to the gyroscope once, however many cards there are', async () => {
    mockPolicy.gyro = true;
    const listen = jest
      .spyOn(Gyroscope, 'addListener')
      .mockReturnValue({ remove: jest.fn() } as unknown as ReturnType<
        typeof Gyroscope.addListener
      >);
    await render(<DishRail dishes={[1, 2, 3].map((n) => dish(`Dish ${n}`, n * 100))} />);
    expect(listen).toHaveBeenCalledTimes(1);
  });

  it('caps its text at the tile font scale so it never clips', async () => {
    await render(<DishRail dishes={[dish('Biryani', 194000)]} />);
    for (const text of ['Biryani', '₹1,940']) {
      expect(screen.getByText(text).props.maxFontSizeMultiplier).toBe(tokens.font.maxScale.tile);
    }
  });
});

describe('Kadhai3D', () => {
  it('is one labelled picture and steams only with enough RAM', async () => {
    const { unmount } = await show(<Kadhai3D />, 'kadhai-3d');
    expect(byTestId('kadhai-3d').props.accessibilityLabel).toMatch(/kadhai of chole/);
    expect(nodes('skRect')).toHaveLength(2);
    // On a short screen the whole scene is smaller, not cut off (`show` lays it out 300 dp high).
    expect(styleOf('kadhai-3d')).toMatchObject({
      height: tokens.size.kadhai.height,
      flexShrink: 1,
    });
    const { height, width } = tokens.size.kadhai;
    const scale = 300 / height;
    // Inside the group that every canvas has.
    expect(nodes('skGroup')[1]?.props.transform).toEqual([
      { translateX: (360 - width * scale) / 2 },
      { translateY: 0 },
      { scale },
    ]);
    await unmount();
    mockPolicy.lowRam = true;
    await show(<Kadhai3D />, 'kadhai-3d');
    expect(nodes('skRect')).toHaveLength(1);
  });
});

describe('SuccessTile', () => {
  const images = [PHOTO, PHOTO, PHOTO, PHOTO];

  it('shows three whole photos, in place at once under Reduce motion', async () => {
    mockPolicy.reduced = true;
    await render(<SuccessTile images={images} playKey={1} />);
    const photos = screen.getAllByTestId('photo', { includeHiddenElements: true });
    expect(photos).toHaveLength(3);
    for (const { props } of photos) {
      // Sized as 100% of the frame: `absoluteFill` alone drew the photo at its pixel size.
      expect(StyleSheet.flatten(props.style)).toMatchObject({ width: '100%', height: '100%' });
      expect(props.resizeMode).toBe('cover');
    }
    expect(styleOf('success-photo-0').opacity).toBe(1);
  });

  it('starts with the photos still hidden when motion is allowed', async () => {
    await render(<SuccessTile images={images} playKey={1} />);
    expect(styleOf('success-photo-0').opacity).toBe(0);
  });
});

describe('InvoicePaper', () => {
  it.each(['redact', 'guide', 'drop'] as const)(
    'the %s scene is a labelled sample, never the user’s invoice',
    async (scene) => {
      await show(<InvoicePaper scene={scene} />, `invoice-paper-${scene}`);
      const { props } = byTestId(`invoice-paper-${scene}`);
      expect(props.accessibilityLabel).toMatch(/sample invoice|list of orders/);
      // Its full height, or what a short screen leaves it.
      expect(StyleSheet.flatten(props.style)).toMatchObject({
        height: tokens.size.paper[scene].height,
        flexShrink: 1,
        flexGrow: 1,
      });
    },
  );
});

describe('BudgetPlate', () => {
  const SIZE = 316;
  async function renderPlate(share: number, over = false) {
    mockPolicy.reduced = true;
    mockImage = { width: () => 948, height: () => 948 };
    await render(
      <BudgetPlate share={share} over={over}>
        {null}
      </BudgetPlate>,
    );
    await fireEvent(screen.getByTestId('budget-plate'), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: SIZE, height: SIZE } },
    });
  }
  /** The share of the rim that is lit. */
  const lit = () => (nodes('skPath')[0]?.props.end as SharedValue<number>).value;

  it('lights as much of its rim as was spent, and never more than all of it', async () => {
    await renderPlate(0.8);
    expect(lit()).toBe(0.8);
    expect(nodes('skMatrixColorFilter')).toHaveLength(0);
    await screen.unmount();
    await renderPlate(1.4, true);
    expect(lit()).toBe(1);
    expect(nodes('skMatrixColorFilter')).toHaveLength(1);
  });
});

describe('SlipCurtain', () => {
  const SLIPS = [
    { title: '3 days without ordering', detail: 'Your longest is 17' },
    { title: '₹421 less than November', detail: 'At this point in the month' },
  ];
  const curtain = () => screen.getByTestId('slip');
  async function renderCurtain(slips = SLIPS) {
    await render(<SlipCurtain slips={slips} light={daylight(9)} />);
    await fireEvent(curtain(), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 76 } },
    });
  }

  it('reads a slip out, and the next one after a tap, round and round', async () => {
    mockPolicy.reduced = true;
    await renderCurtain();
    expect(curtain()).toHaveProp(
      'accessibilityLabel',
      '3 days without ordering. Your longest is 17',
    );
    await fireEvent.press(curtain());
    expect(curtain()).toHaveProp(
      'accessibilityLabel',
      '₹421 less than November. At this point in the month',
    );
    await fireEvent.press(curtain());
    expect(curtain()).toHaveProp(
      'accessibilityLabel',
      '3 days without ordering. Your longest is 17',
    );
  });

  it('is pushed aside before the next slip comes, however often it is tapped', async () => {
    jest.useFakeTimers();
    try {
      await renderCurtain();
      await fireEvent.press(curtain());
      await fireEvent.press(curtain());
      expect(curtain().props.accessibilityLabel).toMatch(/^3 days/);
      await act(async () => jest.advanceTimersByTime(1000));
      expect(curtain().props.accessibilityLabel).toMatch(/^₹421/);
    } finally {
      jest.useRealTimers();
    }
  });

  it('is no button when there is no other slip', async () => {
    await renderCurtain(SLIPS.slice(0, 1));
    expect(curtain()).toHaveProp('accessibilityRole', 'text');
    expect(curtain()).toBeDisabled();
  });
});

describe('LaidTable', () => {
  it('is drawn once it has a size and its picture, and is no more than decoration', async () => {
    mockImage = { width: () => 1008, height: () => 490 };
    await render(<LaidTable />);
    const table = screen.getByTestId('laid-table', { includeHiddenElements: true });
    expect(table.props.importantForAccessibility).toBe('no-hide-descendants');
    expect(nodes('skImage')).toHaveLength(0);
    await fireEvent(table, 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 336, height: 224 } },
    });
    expect(nodes('skImage')).toHaveLength(1);
  });
});
