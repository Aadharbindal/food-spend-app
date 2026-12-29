/**
 * Sideways dragging that leaves vertical scrolling alone: a gesture is taken over only once it
 * has moved clearly more sideways than up or down.
 */
import { useCallback, useEffect, useMemo, useRef } from 'react';
import {
  PanResponder,
  type GestureResponderEvent,
  type GestureResponderHandlers,
  type ViewProps,
} from 'react-native';
import { useSharedValue, type SharedValue } from 'react-native-reanimated';

/** How far (dp) a finger moves before its direction is judged. */
const SLOP = 4;

export type PanCallbacks = {
  /** `x`: the finger inside the view. `moved`: how far it has come in this drag. In dp. */
  onMove: (x: number, moved: number) => void;
  onEnd: () => void;
  /** The finger lands (a chart shows the value there). `onEnd` follows, even if it scrolls away. */
  onTouch?: (x: number) => void;
};

export type PanHandlers = GestureResponderHandlers &
  Pick<ViewProps, 'onTouchStart' | 'onTouchEnd' | 'onTouchCancel'>;

/**
 * The touch handlers for a view. They stay the same however often the screen renders under the
 * finger: with new ones the drag would be lost. A view that also takes presses has to be inside the
 * one with the handlers: once a press has the touch, only what is around it is asked about a drag.
 */
export function useHorizontalPan(callbacks: PanCallbacks) {
  const latest = useRef(callbacks);
  useEffect(() => {
    latest.current = callbacks;
  });
  const onMove = useCallback<PanCallbacks['onMove']>((x, moved) => {
    latest.current.onMove(x, moved);
  }, []);
  const onEnd = useCallback(() => latest.current.onEnd(), []);
  const onTouch = useCallback((x: number) => latest.current.onTouch?.(x), []);
  const watched = callbacks.onTouch !== undefined;
  return useMemo<PanHandlers>(() => {
    // eslint-disable-next-line react-hooks/refs -- React Native calls these on touches, never while rendering
    const { panHandlers } = PanResponder.create({
      onMoveShouldSetPanResponder: (_, { dx, dy }) =>
        Math.abs(dx) > SLOP && Math.abs(dx) > Math.abs(dy),
      onPanResponderMove: ({ nativeEvent }, { dx }) => {
        onMove(nativeEvent.locationX, dx);
      },
      // A scroll view may take a touch back only while it has not become a sideways drag.
      onPanResponderTerminationRequest: (_, { dx, dy }) => Math.abs(dy) > Math.abs(dx),
      onPanResponderRelease: onEnd,
      onPanResponderTerminate: onEnd,
    });
    if (!watched) return panHandlers;
    // Watched, not claimed: claiming a touch as it lands stops the screen from scrolling.
    return {
      ...panHandlers,
      onTouchStart: ({ nativeEvent }: GestureResponderEvent) => onTouch(nativeEvent.locationX),
      onTouchEnd: onEnd,
      onTouchCancel: onEnd,
    };
  }, [onMove, onEnd, onTouch, watched]);
}

export type HorizontalDrag = {
  handlers: PanHandlers;
  /** How far (dp) the view has been dragged altogether, over every drag so far. */
  dragged: SharedValue<number>;
  held: SharedValue<boolean>;
};

/** Dragging as shared values, for animations that follow the finger. */
export function useHorizontalDrag(): HorizontalDrag {
  const dragged = useSharedValue(0);
  const before = useSharedValue(0);
  const held = useSharedValue(false);
  const callbacks = useMemo<PanCallbacks>(
    () => ({
      onMove: (_, moved) => {
        held.set(true);
        dragged.set(before.get() + moved);
      },
      onEnd: () => {
        before.set(dragged.get());
        held.set(false);
      },
    }),
    [dragged, before, held],
  );
  return { handlers: useHorizontalPan(callbacks), dragged, held };
}
