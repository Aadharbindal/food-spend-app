/** The error boundaries, on the app's real routes, around a layout and a Home that throw. */
import '@/features/auth/testing/appMocks';

import { screen } from '@testing-library/react-native';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';

const mockPersonal = 'Asha Verma, 12 MG Road';
const mockBroken = { layout: false };
const mockHideSplash = jest.fn();
/** What Home reads: it cannot draw 'bad'. */
const mockRead = jest.fn<Promise<string>, []>();

jest.mock('expo-router', () => {
  const actual = jest.requireActual<typeof import('expo-router')>('expo-router');
  const SplashScreen = {
    preventAutoHideAsync: () => Promise.resolve(),
    hide: () => mockHideSplash() as unknown,
  };
  // Not a copy: that would load everything the module only loads when asked for.
  return Object.create(actual, { SplashScreen: { value: SplashScreen } }) as typeof actual;
});
jest.mock('@/features/upload/useShareIntake', () => ({
  useShareIntake: () => {
    if (mockBroken.layout) throw new Error(mockPersonal);
  },
}));
jest.mock('@/features/orders/HomeScreen', () => {
  const { useQuery } =
    jest.requireActual<typeof import('@tanstack/react-query')>('@tanstack/react-query');
  return {
    HomeScreen: () => {
      const { data } = useQuery({ queryKey: ['home'], queryFn: () => mockRead() });
      if (data === 'bad') throw new Error(mockPersonal);
      return null;
    },
  };
});

const failed = () => screen.queryByRole('header', { name: 'Something went wrong' });

beforeEach(() => {
  // React reports every error a boundary caught.
  jest.spyOn(console, 'error').mockImplementation(() => undefined);
  mockBroken.layout = false;
  mockHideSplash.mockClear();
  mockRead.mockReset().mockResolvedValue('good');
  fake.reset();
  appGate.reset();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
});
afterEach(() => jest.restoreAllMocks());

describe('the whole app fails', () => {
  beforeEach(() => {
    mockBroken.layout = true;
  });

  it('shows a plain screen without the splash and without what the error says', async () => {
    await renderApp();
    expect(failed()).toBeTruthy();
    expect(mockHideSplash).toHaveBeenCalled();
    expect(screen.queryByText(/Asha/)).toBeNull();
  });

  it('"Try again" shows the same screen while it still fails, and then the app', async () => {
    await renderApp();
    await press('Try again');
    expect(failed()).toBeTruthy();

    mockBroken.layout = false;
    await press('Try again');
    expect(failed()).toBeNull();
    expect(screen).toHavePathname('/');
  });
});

describe('Home fails', () => {
  it('leads to Settings, so export and account delete stay in reach', async () => {
    mockRead.mockResolvedValue('bad');
    await renderApp();
    expect(failed()).toBeTruthy();
    expect(screen.queryByText(/Asha/)).toBeNull();

    await press('Open Settings', 'link');
    expect(screen).toHavePathname('/settings');
    expect(screen.getByRole('button', { name: /^Export my data/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /^Delete account/ })).toBeTruthy();
  });

  it('reads again only when asked to, and shows Home once it can', async () => {
    mockRead.mockResolvedValue('bad');
    await renderApp();
    expect(mockRead).toHaveBeenCalledTimes(1);
    await press('Try again');
    expect(failed()).toBeTruthy();
    expect(mockRead).toHaveBeenCalledTimes(2);

    mockRead.mockResolvedValue('good');
    await press('Try again');
    expect(failed()).toBeNull();
    expect(mockRead).toHaveBeenCalledTimes(3);
  });
});
