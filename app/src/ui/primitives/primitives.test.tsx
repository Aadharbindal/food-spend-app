/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { WifiOff } from 'lucide-react-native';
import { useState, type ReactNode } from 'react';
import {
  Dimensions,
  PanResponder,
  StyleSheet,
  Text as NativeText,
  type PanResponderCallbacks,
  type ViewStyle,
} from 'react-native';
import { getAnimatedStyle } from 'react-native-reanimated';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { MotionPolicy } from '../motion/useMotionPolicy';
import { shadow, tokens } from '../tokens';
import { Banner } from './Banner';
import { Button } from './Button';
import { Chip } from './Chip';
import { GlassCard } from './GlassCard';
import { Icon } from './Icon';
import { Money } from './Money';
import { PressableRow } from './PressableRow';
import { Sheet } from './Sheet';
import { Skeleton } from './Skeleton';
import { TextLink } from './TextLink';

// Skia's official Jest mock, backed by the CanvasKit the environment above loads.
jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('../testing/skiaMock').skiaMock(),
);

jest.mock('expo-router', () => ({ useIsFocused: () => true }));

const mockPolicy: MotionPolicy = { reduced: false, lowRam: false, gyro: false };
jest.mock('../motion/useMotionPolicy', () => ({ useMotionPolicy: () => mockPolicy }));

beforeEach(() => {
  Object.assign(mockPolicy, { reduced: false, lowRam: false, gyro: false });
});

afterEach(() => jest.useRealTimers());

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
  it('lights the button glow only on phones with 3 GiB of RAM or more', async () => {
    const button = <Button label="Save" kind="primary" onPress={jest.fn()} />;
    const glow = () =>
      StyleSheet.flatten(screen.getByRole('button', { name: 'Save' }).props.style).boxShadow;
    const { unmount } = await render(button);
    expect(glow()).toBe(shadow('button', tokens.color.emerald));
    await unmount();
    mockPolicy.lowRam = true;
    await render(button);
    expect(glow()).toBeUndefined();
  });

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

  it('a banner to press is one button, and not announced again at every change', async () => {
    const onPress = jest.fn();
    await render(<Banner message="Adding 3 invoices." action={{ label: 'See', onPress }} />);
    const button = screen.getByRole('button', { name: 'Adding 3 invoices. See' });
    expect(screen.getByText('See')).toHaveStyle({ color: tokens.color.emerald });
    await fireEvent.press(button);
    expect(onPress).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('alert')).toBeNull();
    const inside = JSON.stringify(screen.toJSON());
    expect(inside).not.toContain('polite');
    expect(inside.match(/"accessible":true/g)).toHaveLength(1);
  });

  it('centres a link that wraps, unless it starts at the side', async () => {
    await render(
      <>
        <TextLink label="In the middle" onPress={jest.fn()} />
        <TextLink label="At the side" align="start" onPress={jest.fn()} />
      </>,
    );
    expect(screen.getByText('In the middle')).toHaveStyle({ textAlign: 'center' });
    expect(screen.getByText('At the side')).not.toHaveStyle({ textAlign: 'center' });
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
    const { contentContainerStyle } = screen.getByTestId('sheet-content').props;
    expect(StyleSheet.flatten(contentContainerStyle).paddingBottom).toBe(48 + tokens.space.xxl);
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

    // Called directly: fireEvent skips a view that does not claim a touch at its start.
    const { onLayout } = byTestId('sheet-panel').props;
    await act(async () =>
      onLayout({ nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 420 } } }),
    );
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

describe('PressableRow', () => {
  it('lights up past its text under a finger, and stays inside the screen at its edges', async () => {
    mockPolicy.reduced = true;
    const { rerender } = await render(
      <PressableRow accessibilityRole="button" accessibilityLabel="Edit name">
        <NativeText>Edit name</NativeText>
      </PressableRow>,
    );
    expect(styleOf('row-light').left).toBeLessThan(0);
    expect(animatedStyleOf(byTestId('row-light')).opacity).toBe(0);
    const row = screen.getByRole('button', { name: 'Edit name' });
    await fireEvent(row, 'pressIn');
    await fireEvent(row, 'pressOut');
    await rerender(
      <PressableRow edgeToEdge>
        <NativeText>Edit name</NativeText>
      </PressableRow>,
    );
    expect(styleOf('row-light').left).toBeGreaterThan(0);
  });
});

describe('pulling a sheet down', () => {
  let finger: PanResponderCallbacks;
  type Touch = Parameters<NonNullable<PanResponderCallbacks['onPanResponderMove']>>;
  const at = (dy: number) => [{}, { dx: 0, dy, vy: 0 }] as unknown as Touch;
  beforeEach(() => {
    mockPolicy.reduced = true;
    jest.spyOn(PanResponder, 'create').mockImplementation((given) => {
      finger = given;
      return { panHandlers: {} } as ReturnType<typeof PanResponder.create>;
    });
  });
  afterEach(() => jest.restoreAllMocks());

  it('closes it when let go far down, and not after a short pull', async () => {
    const onClose = jest.fn();
    await render(
      inSafeArea(
        <Sheet open onClose={onClose}>
          <NativeText>Months</NativeText>
        </Sheet>,
      ),
    );
    await act(async () => {
      finger.onPanResponderMove?.(...at(20));
      finger.onPanResponderRelease?.(...at(20));
    });
    expect(onClose).not.toHaveBeenCalled();
    await act(async () => finger.onPanResponderRelease?.(...at(2000)));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  describe('with motion', () => {
    const slideOf = () => {
      const [slide] = (StyleSheet.flatten(animatedStyleOf(byTestId('sheet-panel')))?.transform ??
        []) as { translateY: number }[];
      return slide?.translateY ?? 0;
    };
    function Opened({ keeps }: { keeps: boolean }) {
      const [open, setOpen] = useState(true);
      return (
        <Sheet open={open} onClose={() => setOpen(keeps)}>
          <NativeText>Months</NativeText>
        </Sheet>
      );
    }
    const PULL = 500;
    /** Pulls it far down and lets go; where it is in the moments after. */
    async function letGo(keeps: boolean): Promise<number[]> {
      mockPolicy.reduced = false;
      jest.useFakeTimers();
      await render(inSafeArea(<Opened keeps={keeps} />));
      await act(async () => jest.advanceTimersByTime(2000));
      await act(async () => finger.onPanResponderMove?.(...at(PULL)));
      await act(async () => {
        finger.onPanResponderRelease?.(...at(PULL));
        // The app is busy: these frames pass before it renders again.
        jest.advanceTimersByTime(64);
      });
      const places = [slideOf()];
      for (let frame = 0; frame < 10; frame += 1) {
        await act(async () => jest.advanceTimersByTime(16));
        places.push(slideOf());
      }
      return places;
    }

    it('goes on down from the finger, never back up first', async () => {
      const places = await letGo(false);
      expect(Math.min(...places)).toBeGreaterThanOrEqual(PULL);
      expect(places).toEqual([...places].sort((a, b) => a - b));
    });

    it('comes back up when what is in it has to stay', async () => {
      const places = await letGo(true);
      expect(places.at(-1)).toBeLessThan(PULL);
    });
  });
});
