import { render } from '@testing-library/react-native';
import {
  PanResponder,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
  type PanResponderCallbacks,
  type PanResponderGestureState,
} from 'react-native';

import { useSheetDrag, type SheetDrag } from './useSheetDrag';

/** The callbacks the hook gave React Native, called by hand as a finger would. */
let finger: PanResponderCallbacks;
const callbacks = { onDrag: jest.fn(), onDrop: jest.fn() };
const latest = {} as { drag: SheetDrag };
function Dragged() {
  Object.assign(latest, { drag: useSheetDrag(400, callbacks) });
  return null;
}

beforeEach(async () => {
  jest.clearAllMocks();
  jest.spyOn(PanResponder, 'create').mockImplementation((given) => {
    finger = given;
    return { panHandlers: {} } as ReturnType<typeof PanResponder.create>; // the handlers themselves are React Native's
  });
  await render(<Dragged />);
});
afterEach(() => jest.restoreAllMocks());

type Touch = Parameters<NonNullable<PanResponderCallbacks['onPanResponderMove']>>;
const at = (dy: number, { dx = 0, vy = 0 } = {}) =>
  [{}, { dx, dy, vy } as PanResponderGestureState] as unknown as Touch;
const scrollTo = (y: number) =>
  latest.drag.onScroll({
    nativeEvent: { contentOffset: { x: 0, y } },
  } as NativeSyntheticEvent<NativeScrollEvent>);

describe('useSheetDrag', () => {
  it('takes over a pull down only, and only once the list is at its top', () => {
    const takes = (...touch: Touch) => finger.onMoveShouldSetPanResponder?.(...touch);
    expect([takes(...at(3)), takes(...at(-20)), takes(...at(10, { dx: 20 }))]).toEqual([
      false,
      false,
      false,
    ]);
    expect(takes(...at(10))).toBe(true);
    scrollTo(30);
    expect(takes(...at(10))).toBe(false);
    scrollTo(0);
    expect(takes(...at(10))).toBe(true);
    expect(finger.onPanResponderTerminationRequest?.(...at(10))).toBe(false);
  });

  it('follows the finger down, and never lifts the sheet off the bottom', () => {
    finger.onPanResponderMove?.(...at(60));
    finger.onPanResponderMove?.(...at(-10));
    expect(callbacks.onDrag.mock.calls).toEqual([[60], [0]]);
  });

  it('closes after a long pull or a quick one, not after a short one', () => {
    finger.onPanResponderRelease?.(...at(110));
    finger.onPanResponderRelease?.(...at(30, { vy: 0.9 }));
    finger.onPanResponderRelease?.(...at(30));
    finger.onPanResponderTerminate?.(...at(300));
    expect(callbacks.onDrop.mock.calls).toEqual([[true], [true], [false], [false]]);
  });
});
