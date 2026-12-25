import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { AccessibilityInfo, ScrollView, type ViewStyle } from 'react-native';
import Animated, { getAnimatedStyle } from 'react-native-reanimated';

import { useHideOnScroll } from './useHideOnScroll';

jest.mock('./useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: false, gyro: false }),
}));

const DISTANCE = 100;
const animatedStyleOf = getAnimatedStyle as unknown as (element: unknown) => ViewStyle;

function List() {
  const { onScroll, style } = useHideOnScroll(DISTANCE);
  return (
    <>
      <ScrollView testID="list" onScroll={onScroll} />
      <Animated.View testID="button" style={style} />
    </>
  );
}

let screenReaderChanged: (on: boolean) => void;

async function show({ screenReader = false } = {}) {
  jest.spyOn(AccessibilityInfo, 'isScreenReaderEnabled').mockResolvedValue(screenReader);
  jest.spyOn(AccessibilityInfo, 'addEventListener').mockImplementation(((
    _: string,
    listener: typeof screenReaderChanged,
  ) => {
    screenReaderChanged = listener;
    return { remove: jest.fn() };
  }) as never);
  await render(<List />);
  // Reanimated's Jest build lets a style follow its value only from the frame after the render, and
  // runs frames in order: past this one, a scroll shows in the style at once.
  await act(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));
}
afterEach(() => jest.restoreAllMocks());

async function scrollTo(...offsets: number[]) {
  for (const y of offsets) {
    await fireEvent.scroll(screen.getByTestId('list'), {
      nativeEvent: { contentOffset: { x: 0, y } },
    });
  }
}
const place = () => animatedStyleOf(screen.getByTestId('button')).transform;
const SHOWN = [{ translateY: 0 }];
const AWAY = [{ translateY: DISTANCE }];

it('goes away while scrolling down and is back on scrolling up', async () => {
  await show();
  expect(place()).toEqual(SHOWN);
  await scrollTo(10, 60, 300);
  expect(place()).toEqual(AWAY);
  await scrollTo(290);
  expect(place()).toEqual(AWAY); // a tremble
  await scrollTo(280);
  expect(place()).toEqual(SHOWN);
});

it('is always there at the top', async () => {
  await show();
  await scrollTo(20);
  expect(place()).toEqual(AWAY);
  await scrollTo(0);
  expect(place()).toEqual(SHOWN);
});

it('stays while a screen reader is on, and comes back when one is turned on', async () => {
  await show({ screenReader: true });
  await scrollTo(60, 300);
  expect(place()).toEqual(SHOWN);
  await act(async () => screenReaderChanged(false));
  await scrollTo(400);
  expect(place()).toEqual(AWAY);
  await act(async () => screenReaderChanged(true));
  expect(place()).toEqual(SHOWN);
});
