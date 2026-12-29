import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { authenticateAsync, getEnrolledLevelAsync } from 'expo-local-authentication';
import { allowScreenCaptureAsync, preventScreenCaptureAsync } from 'expo-screen-capture';
import { BackHandler, Text } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { mockAppState } from '@/lib/testing/appState';
import { CurtainContext } from '@/ui/motion/curtain';

import { LockedApp, type LockedAppProps } from './LockedApp';

jest.mock('expo-local-authentication', () => ({
  SecurityLevel: { NONE: 0 },
  getEnrolledLevelAsync: jest.fn(),
  authenticateAsync: jest.fn(),
}));
jest.mock('expo-screen-capture', () => ({
  preventScreenCaptureAsync: jest.fn(() => Promise.resolve()),
  allowScreenCaptureAsync: jest.fn(() => Promise.resolve()),
}));
jest.mock('@/ui/primitives/GradientFill', () => ({ GradientFill: () => null }));
const mockGate = { restored: true, signOut: jest.fn(() => Promise.resolve()) };
jest.mock('@/features/auth/AuthGate', () => ({ useAuthGate: () => mockGate }));

const ask = jest.mocked(authenticateAsync);
const CANCELLED = { success: false, error: 'user_cancel' } as const;
const METRICS = {
  frame: { x: 0, y: 0, width: 360, height: 800 },
  insets: { top: 24, right: 0, bottom: 24, left: 0 },
};
const app = (enabled: LockedAppProps['enabled'], film = false) => (
  <SafeAreaProvider initialMetrics={METRICS}>
    <CurtainContext value={film}>
      <LockedApp enabled={enabled}>
        <Text>My orders</Text>
      </LockedApp>
    </CurtainContext>
  </SafeAreaProvider>
);
/** What a screen reader and the eye find: the cover hides the app from both. */
const seen = () => screen.queryByText('My orders') !== null && !screen.queryByTestId('lock-cover');
const lockScreen = () => screen.queryByRole('header', { name: 'Spendish is locked' });

let phone: ReturnType<typeof mockAppState>;
let now = 1_000_000;
const away = async (ms: number) => {
  await act(async () => phone.change('background'));
  now += ms;
  await act(async () => phone.change('active'));
};

beforeEach(() => {
  phone = mockAppState();
  jest.spyOn(Date, 'now').mockImplementation(() => now);
  jest.mocked(getEnrolledLevelAsync).mockReset().mockResolvedValue(1);
  ask.mockReset().mockResolvedValue({ success: true });
  jest.mocked(preventScreenCaptureAsync).mockClear();
  jest.mocked(allowScreenCaptureAsync).mockClear();
  mockGate.restored = true;
  mockGate.signOut.mockClear();
});
afterEach(() => jest.restoreAllMocks());

it('shows nothing until it knows whether there is a lock, and then the app if there is none', async () => {
  await render(app(undefined));
  expect(seen()).toBe(false);
  expect(lockScreen()).toBeNull();
  await screen.rerender(app(false));
  expect(seen()).toBe(true);
  expect(ask).not.toHaveBeenCalled();
  expect(preventScreenCaptureAsync).not.toHaveBeenCalled();
});

it('asks by itself as the app opens, and opens it', async () => {
  await render(app(true));
  expect(ask).toHaveBeenCalledTimes(1);
  expect(seen()).toBe(true);
  expect(preventScreenCaptureAsync).toHaveBeenCalledTimes(1);
});

it('waits for the opening film to end before it asks', async () => {
  await render(app(true, true));
  expect(ask).not.toHaveBeenCalled();
  expect(seen()).toBe(false);
  await screen.rerender(app(true));
  expect(ask).toHaveBeenCalledTimes(1);
});

it('stays locked when that is cancelled: Unlock asks again, and signing out is the other way', async () => {
  ask.mockResolvedValueOnce(CANCELLED);
  await render(app(true));
  expect(lockScreen()).not.toBeNull();
  expect(seen()).toBe(false);
  expect(ask).toHaveBeenCalledTimes(1);
  await fireEvent.press(screen.getByRole('button', { name: 'Sign out' }));
  expect(mockGate.signOut).toHaveBeenCalledTimes(1);
  await fireEvent.press(screen.getByRole('button', { name: 'Unlock' }));
  expect(seen()).toBe(true);
});

it('does not ask over and over when the PIN screen it opened was left', async () => {
  let answer = (_: typeof CANCELLED) => undefined as void;
  ask.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
  await render(app(true));
  await act(async () => phone.change('background'));
  await act(async () => {
    phone.change('active');
    answer(CANCELLED);
  });
  expect(lockScreen()).not.toBeNull();
  expect(ask).toHaveBeenCalledTimes(1);
});

it('locks after more than a minute away, not before', async () => {
  await render(app(true));
  await away(59_000);
  expect(seen()).toBe(true);
  expect(ask).toHaveBeenCalledTimes(1);
  ask.mockResolvedValue(CANCELLED);
  await away(61_000);
  expect(seen()).toBe(false);
  expect(ask).toHaveBeenCalledTimes(2);
});

it('locks when the clock was put back meanwhile', async () => {
  await render(app(true));
  ask.mockResolvedValue(CANCELLED);
  await away(-5_000);
  expect(seen()).toBe(false);
});

it('covers the app the moment it goes to the background', async () => {
  await render(app(true));
  await act(async () => phone.change('background'));
  expect(seen()).toBe(false);
  await act(async () => phone.change('active'));
  expect(seen()).toBe(true);
});

it('never locks without the setting', async () => {
  await render(app(false));
  await away(3_600_000);
  expect(seen()).toBe(true);
});

it('does not lock out whoever turns it on, or has just signed in', async () => {
  await render(app(false));
  await screen.rerender(app(true));
  expect(seen()).toBe(true);
  await screen.rerender(app(false));
  expect(allowScreenCaptureAsync).toHaveBeenCalledTimes(1);
  await screen.unmount();
  mockGate.restored = false;
  await render(app(true));
  expect(seen()).toBe(true);
  expect(ask).not.toHaveBeenCalled();
});

it('lets the user in when the phone has no lock any more', async () => {
  jest.mocked(getEnrolledLevelAsync).mockResolvedValue(0);
  await render(app(true));
  expect(seen()).toBe(true);
});

it('closes the app on Back instead of going back under the lock', async () => {
  const listen = jest.spyOn(BackHandler, 'addEventListener');
  const exit = jest.spyOn(BackHandler, 'exitApp').mockImplementation(() => undefined);
  ask.mockResolvedValue(CANCELLED);
  await render(app(true));
  expect(listen.mock.calls[0]?.[1]({} as never)).toBe(true);
  expect(exit).toHaveBeenCalledTimes(1);
});
