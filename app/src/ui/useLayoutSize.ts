import { useCallback, useState } from 'react';
import type { LayoutChangeEvent } from 'react-native';

export type LayoutSize = { width: number; height: number };

/**
 * A view's own size, measured on layout: pass the returned handler as the view's `onLayout`.
 * Both sides are 0 until the first layout, so drawings that need a size skip that first frame.
 */
export function useLayoutSize(): [LayoutSize, (event: LayoutChangeEvent) => void] {
  const [size, setSize] = useState<LayoutSize>({ width: 0, height: 0 });
  const onLayout = useCallback((event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    setSize((current) =>
      current.width === width && current.height === height ? current : { width, height },
    );
  }, []);
  return [size, onLayout];
}
