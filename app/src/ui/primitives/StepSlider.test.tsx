import { act, fireEvent, render, screen } from '@testing-library/react-native';
import {
  PanResponder,
  type PanResponderCallbacks,
  type PanResponderGestureState,
  type ViewStyle,
} from 'react-native';
import { getAnimatedStyle } from 'react-native-reanimated';

import { tick } from '../haptics';
import { tokens } from '../tokens';
import { StepSlider, type StepSliderProps } from './StepSlider';

jest.mock('../haptics', () => ({ tick: jest.fn() }));
jest.mock('../motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));

const { thumb } = tokens.size.slider;
const WAY = 300;

async function show(
  value: number,
  onChange: (value: number) => void,
  { max = 4, stride }: Partial<StepSliderProps> = {},
) {
  await render(
    <StepSlider
      label="Orders a week"
      value={value}
      max={max}
      stride={stride}
      valueText={`${value}`}
      onChange={onChange}
    />,
  );
  const slider = screen.getByRole('adjustable', { name: 'Orders a week' });
  await fireEvent(slider, 'layout', {
    nativeEvent: { layout: { width: WAY + thumb, height: 48 } },
  });
  return slider;
}
const pressAt = (slider: Awaited<ReturnType<typeof show>>, part: number) =>
  act(async () =>
    slider.props.onClick?.({
      nativeEvent: { locationX: thumb / 2 + part * WAY },
      persist: () => undefined,
    }),
  );

beforeEach(() => jest.mocked(tick).mockClear());

it('goes to the nearest step, with a tick, and not to the one it is on', async () => {
  const onChange = jest.fn();
  const slider = await show(3, onChange);
  await pressAt(slider, 0.52);
  expect(onChange).toHaveBeenLastCalledWith(2);
  await pressAt(slider, 0.5);
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(tick).toHaveBeenCalledTimes(1);
  await pressAt(slider, 2);
  expect(onChange).toHaveBeenLastCalledWith(4);
});

it('moves by one for a screen reader, and stops at the ends', async () => {
  const onChange = jest.fn();
  const slider = await show(1, onChange);
  const move = (actionName: string) =>
    act(async () => slider.props.onAccessibilityAction({ nativeEvent: { actionName } }));
  await move('decrement');
  expect(onChange).toHaveBeenLastCalledWith(0);
  await move('decrement');
  expect(onChange).toHaveBeenCalledTimes(1);
  await move('increment');
  expect(onChange).toHaveBeenLastCalledWith(1);
});

describe('under a finger', () => {
  /** The callbacks the slider gave React Native, called by hand as a finger would. */
  let finger: PanResponderCallbacks;
  beforeEach(() => {
    jest.spyOn(PanResponder, 'create').mockImplementation((callbacks) => {
      finger = callbacks;
      return { panHandlers: {} } as ReturnType<typeof PanResponder.create>; // the handlers themselves are React Native's
    });
  });
  afterEach(() => jest.restoreAllMocks());

  type Touch = Parameters<NonNullable<PanResponderCallbacks['onPanResponderMove']>>;
  /** A finger that landed at `from` (dp along the way) and has moved by `dx`. */
  const drag = (from: number, dx: number) =>
    act(async () =>
      finger.onPanResponderMove?.(
        ...([
          { nativeEvent: { locationX: thumb / 2 + from + dx } },
          { dx } as PanResponderGestureState,
        ] as unknown as Touch),
      ),
    );
  const letGo = () =>
    act(async () => finger.onPanResponderRelease?.(...([{}, {}] as unknown as Touch)));
  const animatedStyleOf = getAnimatedStyle as unknown as (element: unknown) => ViewStyle;
  const knobAt = () =>
    animatedStyleOf(screen.getByTestId('slider-knob', { includeHiddenElements: true })).transform;

  it('stays with it between two steps, and rests on the nearest when let go', async () => {
    const onChange = jest.fn();
    await show(2, onChange);
    // Taken by its edge: it does not jump to the finger.
    await drag(WAY / 2 + 10, 0);
    expect(knobAt()).toEqual([{ translateX: 150 }]);
    await drag(WAY / 2 + 10, 50);
    expect(knobAt()).toEqual([{ translateX: 200 }]);
    expect(onChange).toHaveBeenLastCalledWith(3);
    await letGo();
    expect(knobAt()).toEqual([{ translateX: 225 }]);
  });

  it('comes to a finger that landed elsewhere, and stops at the ends', async () => {
    const onChange = jest.fn();
    await show(0, onChange);
    await drag(200, 10);
    expect(knobAt()).toEqual([{ translateX: 210 }]);
    await drag(200, 900);
    expect(knobAt()).toEqual([{ translateX: WAY }]);
    expect(onChange).toHaveBeenLastCalledWith(4);
  });
});

it('with many small steps ticks once in a while, and moves by that much for a screen reader', async () => {
  const onChange = jest.fn();
  const slider = await show(18, onChange, { max: 100, stride: 10 });
  await pressAt(slider, 0.19);
  expect(onChange).toHaveBeenLastCalledWith(19);
  expect(tick).not.toHaveBeenCalled();
  await pressAt(slider, 0.21);
  expect(tick).toHaveBeenCalledTimes(1);
  await act(async () =>
    slider.props.onAccessibilityAction({ nativeEvent: { actionName: 'increment' } }),
  );
  expect(onChange).toHaveBeenLastCalledWith(31);
});
