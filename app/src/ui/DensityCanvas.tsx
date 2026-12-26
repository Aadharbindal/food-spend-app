import { Canvas, Group, type CanvasProps } from '@shopify/react-native-skia';
import { PixelRatio, useWindowDimensions } from 'react-native';

/** Skia for Android reads the screen's density once, as the app starts, and draws by it for good. */
const DRAWN_AT = PixelRatio.get();

/**
 * Skia's `Canvas`, for every drawing in the app. When the density changes while the app is open
 * (the phone's display size, another screen of a foldable), it makes up for the old one Skia goes
 * on drawing by; without that a drawing is larger or smaller than the view it is in.
 */
export function DensityCanvas({ children, ...canvas }: CanvasProps) {
  const { scale } = useWindowDimensions();
  return (
    <Canvas {...canvas}>
      <Group transform={[{ scale: scale / DRAWN_AT }]}>{children}</Group>
    </Canvas>
  );
}
