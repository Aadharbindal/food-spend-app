import { act, fireEvent, render, screen, within } from '@testing-library/react-native';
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

const slider = (props: Pick<StepSliderProps, 'value' | 'onChange'> & Partial<StepSliderProps>) => (
  <StepSlider label="Orders a week" max={4} valueText={`${props.value}`} {...props} />
);
async function show(
  value: number,
  onChange: (value: number) => void,
  more: Partial<StepSliderProps> = {},
) {
  await render(slider({ value, onChange, ...more }));
  const shown = screen.getByRole('adjustable', { name: 'Orders a week' });
  await fireEvent(shown, 'layout', {
    nativeEvent: { layout: { width: WAY + thumb, height: 48 } },
  });
  return shown;
}
const pressAt = (shown: Awaited<ReturnType<typeof show>>, part: number) =>
  act(async () =>
    shown.props.onClick?.({
      nativeEvent: { locationX: thumb / 2 + part * WAY },
      persist: () => undefined,
    }),
  );

beforeEach(() => jest.mocked(tick).mockClear());

it('goes to the nearest step, with a tick, and not to the one it is on', async () => {
  const onChange = jest.fn();
  const shown = await show(3, onChange);
  await pressAt(shown, 0.52);
  expect(onChange).toHaveBeenLastCalledWith(2);
  await pressAt(shown, 0.5);
  expect(onChange).toHaveBeenCalledTimes(1);
  expect(tick).toHaveBeenCalledTimes(1);
  await pressAt(shown, 2);
  expect(onChange).toHaveBeenLastCalledWith(4);
});

it('moves by one for a screen reader, and stops at the ends', async () => {
  const onChange = jest.fn();
  const shown = await show(1, onChange);
  const move = (actionName: string) =>
    act(async () => shown.props.onAccessibilityAction({ nativeEvent: { actionName } }));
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
      // The handlers themselves are React Native's; this marks the view that got them.
      return { panHandlers: { testID: 'drag-area' } } as unknown as ReturnType<
        typeof PanResponder.create
      >;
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
  /** Reanimated's Jest build brings a style up to date in a timer, not at once. */
  const knobAt = async () => {
    await act(() => new Promise<void>((resolve) => setTimeout(resolve, 0)));
    return animatedStyleOf(screen.getByTestId('slider-knob', { includeHiddenElements: true }))
      .transform;
  };

  it('is asked about a drag though the press has the touch: only what is around that is', async () => {
    await show(2, jest.fn());
    const around = within(screen.getByTestId('drag-area'));
    expect(around.getByRole('adjustable', { name: 'Orders a week' })).toBeOnTheScreen();
  });

  it('stays with it between two steps, and rests on the nearest when let go', async () => {
    const onChange = jest.fn();
    await show(2, onChange);
    // Taken by its edge: it does not jump to the finger.
    await drag(WAY / 2 + 10, 0);
    expect(await knobAt()).toEqual([{ translateX: 150 }]);
    await drag(WAY / 2 + 10, 50);
    expect(await knobAt()).toEqual([{ translateX: 200 }]);
    expect(onChange).toHaveBeenLastCalledWith(3);
    await letGo();
    expect(await knobAt()).toEqual([{ translateX: 225 }]);
  });

  it('keeps hold of a drag while its screen renders again with another callback', async () => {
    const first = jest.fn();
    const next = jest.fn();
    await show(2, first);
    await drag(WAY / 2, 40);
    const made = jest.mocked(PanResponder.create).mock.calls.length;
    await screen.rerender(slider({ value: 3, onChange: next }));
    // Another responder would count the finger's way from here on.
    expect(PanResponder.create).toHaveBeenCalledTimes(made);
    await drag(WAY / 2, 140);
    expect(next).toHaveBeenLastCalledWith(4);
  });

  it('comes to a finger that landed elsewhere, and stops at the ends', async () => {
    const onChange = jest.fn();
    await show(0, onChange);
    await drag(200, 10);
    expect(await knobAt()).toEqual([{ translateX: 210 }]);
    await drag(200, 900);
    expect(await knobAt()).toEqual([{ translateX: WAY }]);
    expect(onChange).toHaveBeenLastCalledWith(4);
  });
});

it('with many small steps ticks once in a while, and moves by that much for a screen reader', async () => {
  const onChange = jest.fn();
  const shown = await show(18, onChange, { max: 100, stride: 10 });
  await pressAt(shown, 0.19);
  expect(onChange).toHaveBeenLastCalledWith(19);
  expect(tick).not.toHaveBeenCalled();
  await pressAt(shown, 0.21);
  expect(tick).toHaveBeenCalledTimes(1);
  await act(async () =>
    shown.props.onAccessibilityAction({ nativeEvent: { actionName: 'increment' } }),
  );
  expect(onChange).toHaveBeenLastCalledWith(31);
});
