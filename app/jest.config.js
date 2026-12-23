// Jest runs the app's unit and component tests on the jest-expo preset (native modules mocked).
// Coverage floor (spec 7.11): 85% statements and branches per directory. A directory gets its
// threshold entry once it holds source: Jest fails a threshold path that matches no files.
// src/features/ joins in M3 Task 5.
const FLOOR = { statements: 85, branches: 85 };

/** @type {import('jest').Config} */
module.exports = {
  preset: 'jest-expo',
  setupFiles: ['<rootDir>/jest.setup-env.js'],
  // jest-expo's documented pattern: transpile React Native and Expo packages, nothing else.
  transformIgnorePatterns: [
    'node_modules/(?!((jest-)?react-native|@react-native(-community)?)|expo(nent)?|@expo(nent)?/.*|@expo-google-fonts/.*|react-navigation|@react-navigation/.*|@sentry/react-native|native-base|react-native-svg|standard-navigation)',
  ],
  moduleNameMapper: { '^@/(.*)$': '<rootDir>/src/$1' },
  testPathIgnorePatterns: ['/node_modules/', '/android/', '/ios/'],
  collectCoverageFrom: ['src/**/*.{ts,tsx}', '!src/types/**', '!src/**/*.test.{ts,tsx}'],
  coverageReporters: ['text', 'text-summary'],
  coverageThreshold: {
    './src/lib/': FLOOR,
  },
};
