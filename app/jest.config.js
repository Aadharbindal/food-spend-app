// Jest runs the app's unit and component tests on the jest-expo preset (native modules mocked).
// Coverage floor (spec 7.11): 85% statements and branches per directory. A directory gets its
// threshold entry once it holds source: Jest fails a threshold path that matches no files.
const FLOOR = { statements: 85, branches: 85 };

const { transform } = require('jest-expo/jest-preset');

/** @type {import('jest').Config} */
module.exports = {
  preset: 'jest-expo',
  // The suites that load every route or Skia take several hundred MB each: with one worker per core
  // an 8 GB laptop runs out of memory, and tests time out at random.
  maxWorkers: 2,
  // FlashList's own setup gives its rows a size, so a long list draws only what fits.
  setupFiles: ['<rootDir>/jest.setup-env.js', '@shopify/flash-list/jestSetup'],
  // jest-expo's documented pattern: transpile React Native and Expo packages, nothing else.
  // FlashList is added: it ships ES modules only.
  transformIgnorePatterns: [
    'node_modules/(?!((jest-)?react-native|@react-native(-community)?)|expo(nent)?|@expo(nent)?/.*|@expo-google-fonts/.*|react-navigation|@react-navigation/.*|@sentry/react-native|native-base|react-native-svg|standard-navigation|@shopify/react-native-skia|@shopify/flash-list)',
  ],
  transform: {
    ...transform,
    // Our packed frame sequences are bundled files too (metro.config.js).
    '\\.frames$': require.resolve('jest-expo/src/preset/assetFileTransformer.js'),
  },
  moduleNameMapper: {
    '^@/(.*)$': '<rootDir>/src/$1',
    // Its "react-native" export is an .mjs file, which Jest does not transform: use the CommonJS build.
    '^lucide-react-native$':
      '<rootDir>/node_modules/lucide-react-native/dist/cjs/lucide-react-native.js',
  },
  // Reanimated's documented Jest resolver: loads its web build of the native-only modules.
  resolver: 'react-native-reanimated/jest/resolver',
  testPathIgnorePatterns: ['/node_modules/', '/android/', '/ios/'],
  collectCoverageFrom: [
    'src/**/*.{ts,tsx}',
    '!src/types/**',
    '!src/**/*.test.{ts,tsx}',
    '!src/**/testing/**',
  ],
  coverageReporters: ['text', 'text-summary'],
  coverageThreshold: {
    './src/lib/': FLOOR,
    './src/features/': FLOOR,
  },
};
