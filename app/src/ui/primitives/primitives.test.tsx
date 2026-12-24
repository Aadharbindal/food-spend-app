/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { WifiOff } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { Dimensions, StyleSheet, Text as NativeText, type ViewStyle } from 'react-native';
import { getAnimatedStyle } from 'react-native-reanimated';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { MotionPolicy } from '../motion/useMotionPolicy';
import { shadow, tokens } from '../tokens';
import { DishCard } from '../visuals/DishCard';
import { Heatmap } from '../visuals/Heatmap';
import { MoneyBar } from '../visuals/MoneyBar';
import { OrbitChips } from '../visuals/OrbitChips';
import { Plate3D } from '../visuals/Plate3D';
import { RewardBurst } from '../visuals/RewardBurst';
import { SpendChart } from '../visuals/SpendChart';
import { Banner } from './Banner';
import { Button } from './Button';
import { Chip } from './Chip';
import { GlassCard } from './GlassCard';
import { Icon } from './Icon';
import { Money } from './Money';
import { Sheet } from './Sheet';
import { Skeleton } from './Skeleton';

// Skia's official Jest mock, backed by the CanvasKit the environment above loads.
jest.mock('@shopify/react-native-skia', () =>
  jest
    .requireActual<{ Mock: (canvasKit: unknown) => unknown }>(
      '@shopify/react-native-skia/lib/module/mock',
    )
    .Mock((globalThis as unknown as { CanvasKit: unknown }).CanvasKit),
);

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('../motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

const PHOTO = { uri: 'test://dish.webp' };

beforeEach(() => {
  Object.assign(mockPolicy, { reduced: false, lowRam: false, gyro: false });
});

afterEach(() => jest.useRealTimers());

type HostNode = { type: string; props: Record<string, unknown>; children: unknown[] | null };

/** Every host node in a rendered tree that matches: reaches the Skia nodes, which have no IDs. */
function findHostNodes(tree: unknown, matches: (node: HostNode) => boolean): HostNode[] {
  if (tree === null || typeof tree !== 'object') return [];
  if (Array.isArray(tree)) return tree.flatMap((child) => findHostNodes(child, matches));
  const node = tree as HostNode;
  return [...(matches(node) ? [node] : []), ...findHostNodes(node.children, matches)];
}

/** Decorative parts are hidden from screen readers, so the queries include hidden elements. */
function byTestId(testID: string) {
  return screen.getByTestId(testID, { includeHiddenElements: true });
}

/** The app root (expo-router) provides the safe area; a sheet reads the bottom inset from it. */
function inSafeArea(children: ReactNode, bottom = 0) {
  const metrics = {
    frame: { x: 0, y: 0, width: 360, height: 780 },
    insets: { top: 24, right: 0, bottom, left: 0 },
  };
  return <SafeAreaProvider initialMetrics={metrics}>{children}</SafeAreaProvider>;
}

// Reanimated's Jest build takes the rendered element; its published type is the web stub's.
const animatedStyleOf = getAnimatedStyle as unknown as (element: unknown) => ViewStyle;

function styleOf(testID: string) {
  return StyleSheet.flatten(byTestId(testID).props.style) ?? {};
}

describe('Money', () => {
  it('Money uses tabular digits and the fee tone colour', async () => {
    await render(<Money paise={5360} size="sm" tone="fee" />);
    const style = StyleSheet.flatten(screen.getByText('₹53.60').props.style);
    expect(style.fontVariant).toEqual(['tabular-nums']);
    expect(style.color).toBe(tokens.color.red);
    expect(style.fontFamily).toBe('Geist');
  });

  it('shows savings in emerald and plain amounts in bone', async () => {
    await render(
      <>
        <Money paise={-4000} size="md" tone="saving" />
        <Money paise={718400} size="hero" />
      </>,
    );
    expect(StyleSheet.flatten(screen.getByText('−₹40').props.style).color).toBe(
      tokens.color.emerald,
    );
    const hero = StyleSheet.flatten(screen.getByText('₹7,184').props.style);
    expect(hero.color).toBe(tokens.color.bone);
    expect(hero.fontSize).toBe(tokens.size.hero.fontSize);
  });
});

describe('Button', () => {
  it('Button exposes its label to screen readers and is disabled while loading', async () => {
    const onPress = jest.fn();
    const { rerender } = await render(<Button label="Save" kind="primary" onPress={onPress} />);

    const button = screen.getByRole('button', { name: 'Save' });
    await fireEvent.press(button);
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(button.props.accessibilityState).toMatchObject({ disabled: false, busy: false });

    await rerender(<Button label="Save" kind="primary" onPress={onPress} loading />);
    const loading = screen.getByRole('button', { name: 'Save' });
    expect(loading.props.accessibilityState).toMatchObject({ disabled: true, busy: true });
    await fireEvent.press(loading);
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('labels danger buttons in ink on red and secondary ones in bone', async () => {
    await render(
      <>
        <Button label="Delete" kind="danger" onPress={jest.fn()} />
        <Button label="Cancel" kind="secondary" onPress={jest.fn()} />
      </>,
    );
    expect(StyleSheet.flatten(screen.getByText('Delete').props.style).color).toBe(tokens.color.ink);
    expect(StyleSheet.flatten(screen.getByText('Cancel').props.style).color).toBe(
      tokens.color.bone,
    );
  });
});

describe('the other primitives', () => {
  it('names an icon for screen readers only when given a label', async () => {
    await render(
      <>
        <Icon icon={WifiOff} label="Offline" />
        <Icon icon={WifiOff} />
      </>,
    );
    expect(screen.getAllByRole('image', { name: 'Offline' })).toHaveLength(1);
  });

  it('announces a banner as an alert and tints a chip by its tone', async () => {
    mockPolicy.reduced = true; // the banner has dropped in
    await render(
      <>
        <Banner message="You're offline. Showing saved data." icon={WifiOff} />
        <Chip label="Check" tone="fee" />
      </>,
    );
    expect(screen.getByRole('alert')).toHaveTextContent("You're offline. Showing saved data.");
    expect(StyleSheet.flatten(screen.getByText('Check').props.style).color).toBe(
      tokens.color.redOnTint,
    );
  });

  it('opens a sheet with a close control and closes it from the scrim', async () => {
    mockPolicy.reduced = true; // the sheet is up and the scrim shown
    const onClose = jest.fn();
    await render(
      inSafeArea(
        <Sheet open onClose={onClose}>
          <NativeText>Fix this order</NativeText>
        </Sheet>,
      ),
    );
    expect(screen.getByText('Fix this order')).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('keeps the sheet content above the navigation bar inset', async () => {
    mockPolicy.reduced = true;
    await render(
      inSafeArea(
        <Sheet open onClose={jest.fn()}>
          <NativeText>Delete order</NativeText>
        </Sheet>,
        48,
      ),
    );
    expect(styleOf('sheet-panel').paddingBottom).toBe(48 + tokens.space.xxl);
  });

  it('starts the sheet below the screen and slides it up from its own height', async () => {
    jest.useFakeTimers(); // frames advance only when the test says so
    await render(
      inSafeArea(
        <Sheet open onClose={jest.fn()}>
          <NativeText>Fix this order</NativeText>
        </Sheet>,
      ),
    );
    const window = Dimensions.get('window').height;
    expect(styleOf('sheet-panel').transform).toEqual([{ translateY: window }]);

    await fireEvent(byTestId('sheet-panel'), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 420 } },
    });
    await act(async () => jest.advanceTimersByTime(1));
    // One frame on: the spring has only just left the sheet's own height.
    const [slide] = (StyleSheet.flatten(animatedStyleOf(byTestId('sheet-panel')))?.transform ??
      []) as { translateY: number }[];
    expect(slide?.translateY).toBeCloseTo(420, 0);
  });

  it('renders nothing of a closed sheet', async () => {
    await render(
      inSafeArea(
        <Sheet open={false} onClose={jest.fn()}>
          <NativeText>Hidden</NativeText>
        </Sheet>,
      ),
    );
    expect(screen.queryByText('Hidden')).toBeNull();
  });

  it('hides a skeleton from screen readers and sizes it as asked', async () => {
    await render(<Skeleton width={120} height={18} radius="xs" />);
    expect(styleOf('skeleton')).toMatchObject({ width: 120, height: 18, borderRadius: 6 });
    expect(byTestId('skeleton').props.accessibilityElementsHidden).toBe(true);
  });

  it('renders a glass card with its content', async () => {
    await render(
      <GlassCard tone="saving">
        <NativeText>Kept for your report</NativeText>
      </GlassCard>,
    );
    expect(screen.getByText('Kept for your report')).toBeOnTheScreen();
  });
});

describe('visuals', () => {
  const MONTHS = [
    { month: '2026-07', total: 520000 },
    { month: '2026-08', total: 610000 },
    { month: '2026-09', total: 480000 },
    { month: '2026-10', total: 650000 },
    { month: '2026-11', total: 608800 },
    { month: '2026-12', total: 718400 },
  ];
  const HEAT = [
    { day: 1, total: 24800 },
    { day: 2, total: 0 },
    { day: 3, total: 96000 },
  ];

  it('every visual renders its end state when reduced motion is on', async () => {
    mockPolicy.reduced = true;
    await render(
      <>
        <SpendChart months={MONTHS} average={597533} />
        <Heatmap heat={HEAT} heavyAbove={60000} month="2026-12" today={3} />
        <MoneyBar food={43700} fees={5360} tax={3540} discount={4000} />
        <DishCard name="Chicken Dum Biryani" totalPaise={194000} rank={1} category="biryani" />
        <Plate3D image={PHOTO} />
        <OrbitChips
          chips={[{ label: '₹18,420', caption: 'in 6 months' }, { label: '62 orders' }]}
        />
        <RewardBurst images={[PHOTO, PHOTO]} />
        <Banner message="Offline" />
      </>,
    );
    // Simulate a layout so the chart measures its width and draws.
    await fireEvent(screen.getByTestId('spend-chart'), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 320, height: 132 } },
    });

    // The line is fully drawn.
    const line = findHostNodes(screen.toJSON(), (node) => node.props.end !== undefined)[0];
    // (Skia's reconciler reads the shared value: the host node holds the number.)
    expect(line?.props.end).toBe(1);
    // Every day has popped in, at full size.
    for (const day of [1, 2, 3]) {
      expect(styleOf(`heat-day-${day}`)).toMatchObject({ opacity: 1, transform: [{ scale: 1 }] });
    }
    // The bar has grown and the discount hatch is shown.
    for (const key of ['food', 'fees', 'tax']) {
      expect(styleOf(`money-bar-${key}`).transform).toEqual([{ scaleX: 1 }]);
    }
    expect(styleOf('money-bar-discount').opacity).toBe(1);
    // The dish rests on the plate and the reward tile has landed at its resting turn.
    expect(styleOf('plate-dish').transform).toEqual([{ translateY: -0 }]);
    expect(styleOf('reward-core')).toMatchObject({
      opacity: 1,
      transform: [{ rotate: '-8deg' }, { scale: 1 }],
    });
    // The orbit stands still: the first chip at the top of its ellipse.
    const [x, y] = styleOf('orbit-chip-0').transform as [
      { translateX: number },
      { translateY: number },
    ];
    expect(x.translateX).toBeCloseTo(0);
    expect(y.translateY).toBeCloseTo(-tokens.size.orbit.y);
    expect(screen.getByRole('alert')).toBeOnTheScreen();
  });

  it('starts the entrances from zero when motion is allowed', async () => {
    await render(<MoneyBar food={100} fees={0} tax={0} discount={0} />);
    expect(styleOf('money-bar-food').transform).toEqual([{ scaleX: 0 }]);
  });

  it('describes the chart, the heatmap, the dish card and the orbit for screen readers', async () => {
    await render(
      <>
        <SpendChart months={MONTHS.slice(4)} average={null} />
        <Heatmap heat={HEAT} heavyAbove={60000} />
        <DishCard name="Kitchen 42 Special" totalPaise={31200} rank={4} category={null} />
        <OrbitChips chips={[{ label: '₹2,130 fees', tone: 'fee' }, { label: 'Biryani ×14' }]} />
      </>,
    );
    expect(screen.getByLabelText('Spending by month: Nov ₹6,088, Dec ₹7,184.')).toBeOnTheScreen();
    expect(
      screen.getByLabelText('Order days: 2 days with orders, 1 heavy. Heaviest day the 3rd, ₹960.'),
    ).toBeOnTheScreen();
    expect(screen.getByLabelText('Number 4, Kitchen 42 Special, ₹312')).toBeOnTheScreen();
    // No category: the plain plate, never a guessed photo.
    expect(screen.getByTestId('plain-plate')).toBeOnTheScreen();
    expect(screen.getByLabelText('₹2,130 fees, Biryani ×14')).toBeOnTheScreen();
  });

  it('draws the coloured glows only on phones with 3 GiB of RAM or more', async () => {
    const scene = (
      <>
        <Button label="Save" kind="primary" onPress={jest.fn()} />
        <Plate3D image={PHOTO} />
        <RewardBurst images={[PHOTO]} />
      </>
    );
    const blurMasks = () =>
      findHostNodes(screen.toJSON(), (node) => node.type === 'skBlurMaskFilter').length;
    const buttonStyle = () =>
      StyleSheet.flatten(screen.getByRole('button', { name: 'Save' }).props.style);

    const { unmount } = await render(scene);
    await fireEvent(byTestId('plate-3d'), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 360 } },
    });
    expect(buttonStyle().boxShadow).toBe(shadow('button', tokens.color.emerald));
    expect(styleOf('reward-core').boxShadow).toBe(shadow('burst', tokens.color.emerald));
    expect(blurMasks()).toBe(1);
    await unmount();

    mockPolicy.lowRam = true;
    await render(scene);
    await fireEvent(byTestId('plate-3d'), 'layout', {
      nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 360 } },
    });
    expect(buttonStyle().boxShadow).toBeUndefined();
    expect(styleOf('reward-core').boxShadow).toBeUndefined();
    expect(blurMasks()).toBe(0);
  });

  it('caps the dish card text at the tile font scale so it never clips', async () => {
    await render(
      <DishCard name="Chicken Dum Biryani" totalPaise={194000} rank={1} category={null} />,
    );
    for (const text of ['#1', 'Chicken Dum Biryani', '₹1,940']) {
      expect(screen.getByText(text).props.maxFontSizeMultiplier).toBe(tokens.font.maxScale.tile);
    }
  });

  it('fills every photo frame with the whole photo, cropped to cover', async () => {
    await render(
      <>
        <DishCard name="Biryani" totalPaise={194000} rank={1} category="biryani" />
        <Plate3D image={PHOTO} />
        <RewardBurst images={[PHOTO]} />
      </>,
    );
    const photos = screen.getAllByTestId('photo', { includeHiddenElements: true });
    expect(photos).toHaveLength(3);
    for (const photo of photos) {
      // Sized as 100% of the frame: `absoluteFill` alone drew the photo at its pixel size.
      expect(StyleSheet.flatten(photo.props.style)).toMatchObject({
        width: '100%',
        height: '100%',
      });
      expect(photo.props.resizeMode).toBe('cover');
    }
  });

  it('says so when a month has no orders yet', async () => {
    await render(<Heatmap heat={[{ day: 1, total: 0 }]} heavyAbove={60000} />);
    expect(screen.getByLabelText('Order days: no orders this month yet.')).toBeOnTheScreen();
  });
});
