import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { tick } from '../haptics';
import { tokens } from '../tokens';
import { StepSlider } from './StepSlider';

jest.mock('../haptics', () => ({ tick: jest.fn() }));
jest.mock('../motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));

const { thumb } = tokens.size.slider;
const WAY = 300;

async function show(value: number, onChange: (value: number) => void) {
  await render(
    <StepSlider
      label="Orders a week"
      value={value}
      max={4}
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
