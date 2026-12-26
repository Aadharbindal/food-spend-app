import { act, render } from '@testing-library/react-native';
import {
  PanResponder,
  type GestureResponderEvent,
  type PanResponderCallbacks,
  type PanResponderGestureState,
} from 'react-native';

import { useHorizontalDrag, useHorizontalPan, type HorizontalDrag } from './useHorizontalPan';

/** The callbacks the hook gave React Native, called by hand as a finger would. */
let finger: PanResponderCallbacks;
beforeEach(() => {
  jest.spyOn(PanResponder, 'create').mockImplementation((callbacks) => {
    finger = callbacks;
    return { panHandlers: {} } as ReturnType<typeof PanResponder.create>; // the handlers themselves are React Native's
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
    expect(finger.onStartShouldSetPanResponder).toBeUndefined();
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

describe('useHorizontalPan with onTouch', () => {
  const callbacks = { onMove: jest.fn(), onEnd: jest.fn(), onTouch: jest.fn() };
  const latestPan = {} as { handlers: ReturnType<typeof useHorizontalPan> };
  function Touched() {
    Object.assign(latestPan, { handlers: useHorizontalPan(callbacks) });
    return null;
  }
  const touchAt = (locationX: number) =>
    ({ nativeEvent: { locationX } }) as unknown as GestureResponderEvent;
  beforeEach(() => jest.clearAllMocks());

  it('leaves a vertical swipe to the scroll view and takes over only a sideways one', async () => {
    await render(<Touched />);
    // A view that claims the touch as it lands stops the scroll view around it from scrolling.
    expect(finger.onStartShouldSetPanResponder?.(...at(0)) ?? false).toBe(false);
    expect(finger.onMoveShouldSetPanResponder?.(...at(3, 30))).toBe(false);
    expect(finger.onMoveShouldSetPanResponder?.(...at(30, 3))).toBe(true);
  });

  it('reports a touch where it lands, and its end when it is lifted or becomes a scroll', async () => {
    await render(<Touched />);
    const { onTouchStart, onTouchEnd, onTouchCancel } = latestPan.handlers;
    onTouchStart?.(touchAt(42));
    expect(callbacks.onTouch).toHaveBeenCalledWith(42);
    onTouchEnd?.(touchAt(42));
    onTouchCancel?.(touchAt(42));
    expect(callbacks.onEnd).toHaveBeenCalledTimes(2);
  });
});
