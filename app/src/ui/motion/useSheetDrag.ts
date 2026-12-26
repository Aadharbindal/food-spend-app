import { useMemo } from 'react';
import {
  PanResponder,
  type GestureResponderHandlers,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from 'react-native';
import { useSharedValue } from 'react-native-reanimated';

/** How far (dp) a finger moves down before it is a drag: less than Android waits to scroll. */
const SLOP = 4;
/** Let go past this share of the sheet's height, or this fast (dp a ms), and it closes. */
const CLOSES = { share: 0.25, speed: 0.5 };

export type SheetDragCallbacks = {
  /** How far (dp) the finger has pulled the sheet down; never negative. */
  onDrag: (down: number) => void;
  /** The finger is off: whether the sheet was pulled far or fast enough to close. */
  onDrop: (closes: boolean) => void;
};

export type SheetDrag = {
  /** For the whole sheet. */
  handlers: GestureResponderHandlers;
  /** For the list in it: while that is scrolled down, a finger scrolls it back up first. */
  onScroll: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
};

/** Pulling a bottom sheet of this height down. Pass callbacks that keep their identity. */
export function useSheetDrag(height: number, { onDrag, onDrop }: SheetDragCallbacks): SheetDrag {
  const scrolled = useSharedValue(0);
  return useMemo(() => {
    const { panHandlers } = PanResponder.create({
      onMoveShouldSetPanResponder: (_, { dx, dy }) =>
        scrolled.get() <= 0 && dy > SLOP && dy > Math.abs(dx),
      onPanResponderMove: (_, { dy }) => onDrag(Math.max(0, dy)),
      onPanResponderTerminationRequest: () => false,
      onPanResponderRelease: (_, { dy, vy }) =>
        onDrop(dy > 0 && (dy > height * CLOSES.share || vy > CLOSES.speed)),
      onPanResponderTerminate: () => onDrop(false),
    });
    return {
      handlers: panHandlers,
      onScroll: ({ nativeEvent }) => {
        scrolled.set(nativeEvent.contentOffset.y);
      },
    };
  }, [height, onDrag, onDrop, scrolled]);
}
