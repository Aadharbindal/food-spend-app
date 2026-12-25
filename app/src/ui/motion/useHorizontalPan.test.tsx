import { act, render } from '@testing-library/react-native';
import {
  PanResponder,
  type PanResponderCallbacks,
  type PanResponderGestureState,
} from 'react-native';

import { useHorizontalDrag, useHorizontalPan, type HorizontalDrag } from './useHorizontalPan';

/** The callbacks the hook gave React Native, called by hand as a finger would. */
let finger: PanResponderCallbacks;
beforeEach(() => {
  jest.spyOn(PanResponder, 'create').mockImplementation((callbacks) => {
    finger = callbacks;
    return {} as ReturnType<typeof PanResponder.create>; // the handlers themselves are React Native's
  });
});
afterEach(() => jest.restoreAllMocks());

type Touch = Parameters<NonNullable<PanResponderCallbacks['onPanResponderMove']>>;
const at = (dx: number, dy = 0, locationX = 0) =>
  [{ nativeEvent: { locationX } }, { dx, dy } as PanResponderGestureState] as unknown as Touch;

const latest = {} as { drag: HorizontalDrag };
function Dragged() {
  Object.assign(latest, { drag: useHorizontalDrag() });
  return null;
}

describe('useHorizontalDrag', () => {
  it('takes over sideways drags only, and leaves taps and scrolling alone', async () => {
    await render(<Dragged />);
    const takes = (dx: number, dy: number) => finger.onMoveShouldSetPanResponder?.(...at(dx, dy));
    expect(finger.onStartShouldSetPanResponder?.(...at(0))).toBe(false);
    expect([takes(3, 0), takes(10, 20), takes(-20, 10)]).toEqual([false, false, true]);
    // Once it is a sideways drag, the scroll view cannot take it back.
    expect(finger.onPanResponderTerminationRequest?.(...at(20, 5))).toBe(false);
  });

  it('adds up one drag after another and knows when it is held', async () => {
    await render(<Dragged />);
    await act(async () => {
      finger.onPanResponderMove?.(...at(10));
      finger.onPanResponderMove?.(...at(30));
    });
    expect([latest.drag.dragged.get(), latest.drag.held.get()]).toEqual([30, true]);
    await act(async () => {
      finger.onPanResponderRelease?.(...at(30));
      finger.onPanResponderMove?.(...at(-5));
      finger.onPanResponderTerminate?.(...at(-5));
    });
    expect([latest.drag.dragged.get(), latest.drag.held.get()]).toEqual([25, false]);
  });
});

it('reports a touch where it lands when asked to', async () => {
  const callbacks = { onMove: jest.fn(), onEnd: jest.fn(), onTouch: jest.fn() };
  function Touched() {
    useHorizontalPan(callbacks);
    return null;
  }
  await render(<Touched />);
  expect(finger.onStartShouldSetPanResponder?.(...at(0))).toBe(true);
  finger.onPanResponderGrant?.(...at(0, 0, 42));
  expect(callbacks.onTouch).toHaveBeenCalledWith(42);
});
