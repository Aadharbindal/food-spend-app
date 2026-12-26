// The jest-expo test environment plus CanvasKit (Skia compiled to WebAssembly), as
// @shopify/react-native-skia's official Jest setup does in its own jestEnv. Test files that render
// Skia opt in with a `@jest-environment ./jest.skia-env.js` docblock, so other files skip the
// WebAssembly load.
const { TestEnvironment } = require('jest-expo/src/preset/nativeEnvironment');
const CanvasKitInit = require('canvaskit-wasm/bin/full/canvaskit');

class SkiaEnvironment extends TestEnvironment {
  async setup() {
    await super.setup();
    this.global.CanvasKit = await CanvasKitInit({});
  }
}

module.exports = SkiaEnvironment;
