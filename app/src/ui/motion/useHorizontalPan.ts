/**
 * Sideways dragging that leaves vertical scrolling alone: a gesture is taken over only once it
 * has moved clearly more sideways than up or down.
 */
import { useMemo } from 'react';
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

/** The touch handlers for a view. Pass callbacks that keep their identity between renders. */
export function useHorizontalPan({ onMove, onEnd, onTouch }: PanCallbacks) {
  return useMemo<PanHandlers>(() => {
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
    if (!onTouch) return panHandlers;
    // Watched, not claimed: claiming a touch as it lands stops the screen from scrolling.
    return {
      ...panHandlers,
      onTouchStart: ({ nativeEvent }: GestureResponderEvent) => onTouch(nativeEvent.locationX),
      onTouchEnd: onEnd,
      onTouchCancel: onEnd,
    };
  }, [onMove, onEnd, onTouch]);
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
