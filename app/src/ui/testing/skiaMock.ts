/**
 * Skia's official Jest mock, backed by the CanvasKit that jest.skia-env.js loads. Test files use
 * it from their own jest.mock factory (see visuals/shaders.test.ts).
 */
export function skiaMock(): unknown {
  const { Mock } = jest.requireActual<{ Mock: (canvasKit: unknown) => unknown }>(
    '@shopify/react-native-skia/lib/module/mock',
  );
  return Mock((globalThis as unknown as { CanvasKit: unknown }).CanvasKit);
}
