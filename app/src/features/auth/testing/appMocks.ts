/**
 * The mocks a test of the app's real routes needs; import this file before anything else. The
 * Supabase client and the phone's storage become in-memory ones, and what draws with Skia draws
 * nothing (those components have their own tests).
 */
import type { ReactNode } from 'react';

jest.mock(
  '@/lib/supabase',
  () => jest.requireActual<typeof import('./fakeSupabase')>('./fakeSupabase').supabaseModule,
);
jest.mock('@react-native-async-storage/async-storage', () =>
  jest.requireActual('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);
jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('./fakeSecureStore')>('./fakeSecureStore').secureStoreModule,
);
jest.mock('@react-native-google-signin/google-signin', () => ({
  GoogleSignin: {
    configure: jest.fn(),
    hasPlayServices: jest.fn(() => Promise.resolve(true)),
    signIn: jest.fn(),
    signOut: jest.fn(() => Promise.resolve(null)),
  },
}));
jest.mock('@/features/launch/LaunchFilm', () => ({
  LaunchFilm: jest.fn(({ children }: { children: ReactNode }) => children),
}));
jest.mock('@/ui/visuals/Kadhai3D', () => ({ Kadhai3D: () => null }));
jest.mock('@/ui/visuals/DishOrbit', () => ({ DishOrbit: () => null }));
jest.mock('@/ui/visuals/Envelope', () => ({ Envelope: () => null }));
jest.mock('@/ui/visuals/SuccessTile', () => ({
  SuccessTile: () => null,
  preloadSuccessTile: () => undefined,
}));
jest.mock('@/ui/visuals/InvoicePaper', () => ({ InvoicePaper: () => null }));
jest.mock('@/ui/visuals/SpendPlates', () => ({ SpendPlates: () => null }));
jest.mock('@/ui/visuals/SpendChart', () => ({ SpendChart: () => null }));
jest.mock('@/ui/visuals/RunChart', () => ({ RunChart: () => null }));
jest.mock('@/ui/visuals/Heatmap', () => ({ Heatmap: () => null }));
jest.mock('@/ui/visuals/DishRail', () => ({ DishRail: () => null }));
jest.mock('@/ui/visuals/PlainPlate', () => ({ PlainPlate: () => null }));
jest.mock('@/ui/visuals/LaidTable', () => ({ LaidTable: () => null }));
jest.mock('@/ui/visuals/SlipCurtain', () => ({
  SlipCurtain: () => null,
  useCurtainGrowth: () => 0,
}));
jest.mock('@/ui/visuals/BudgetPlate', () => ({
  BudgetPlate: ({ children }: { children: unknown }) => children,
}));
jest.mock('@/ui/primitives/GradientFill', () => ({ GradientFill: () => null }));

// The first test of a file loads every route.
jest.setTimeout(60_000);
