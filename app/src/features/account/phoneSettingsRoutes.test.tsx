/** What the settings of this phone do to the whole app, on its real routes. */
import '@/features/auth/testing/appMocks';

import { act, fireEvent, screen } from '@testing-library/react-native';
import { authenticateAsync } from 'expo-local-authentication';
import * as Notifications from 'expo-notifications';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp, settle, signOutFromHome } from '@/features/auth/testing/renderApp';
import { amountsHidden } from '@/lib/amountsHidden';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';
import { NO_SETTINGS, readSettings, saveSettings } from '@/lib/phoneSettings';
import { sampleMode } from '@/lib/sampleMode';

jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
globalThis.fetch = jest.fn(() => Promise.resolve(new Response('{}', { status: 200 })));

const schedule = jest.mocked(Notifications.scheduleNotificationAsync);
const cancel = jest.mocked(Notifications.cancelScheduledNotificationAsync);
const lastResponse = jest.mocked(Notifications.useLastNotificationResponse);
const SUNDAY = { weekday: 0, hour: 19, minute: 0 };
const amounts = () => screen.queryAllByText(/₹\d/).length;
const masks = () => screen.queryAllByText(/₹••••/).length;

beforeEach(() => {
  fake.reset();
  appGate.reset();
  amountsHidden.set(false);
  sampleMode.end();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
  schedule.mockClear();
  cancel.mockClear();
  lastResponse.mockReset().mockReturnValue(null);
  jest.mocked(authenticateAsync).mockReset().mockResolvedValue({ success: true });
});

it('writes no amount on any tab once they are hidden, and all of them again after', async () => {
  await renderApp();
  await act(async () => sampleMode.start());
  await press('Orders', 'tab');
  expect(amounts()).toBeGreaterThan(0);
  await press('Account', 'tab');
  await fireEvent.press(screen.getByRole('switch', { name: /^Hide amounts/ }));
  await settle();
  // The switch must not throw the user back to another tab.
  expect(screen).toHavePathname('/account');
  for (const tab of ['Home', 'Orders', 'Insights']) {
    await press(tab, 'tab');
    expect([tab, amounts()]).toEqual([tab, 0]);
  }
  await press('Orders', 'tab');
  expect(masks()).toBeGreaterThan(0);
  await press('Account', 'tab');
  await fireEvent.press(screen.getByRole('switch', { name: /^Hide amounts/ }));
  await settle();
  await press('Orders', 'tab');
  expect(amounts()).toBeGreaterThan(0);
});

it('locks the app when it is opened, whatever it is opened on', async () => {
  await saveSettings('user-a', { ...NO_SETTINGS, locked: true });
  jest.mocked(authenticateAsync).mockResolvedValue({ success: false, error: 'user_cancel' });
  await renderApp('/settings');
  expect(screen.getByRole('header', { name: 'Spendish is locked' })).toBeTruthy();
  expect(screen.queryByRole('header', { name: 'Settings' })).toBeNull();
  jest.mocked(authenticateAsync).mockResolvedValue({ success: true });
  await press('Unlock');
  expect(screen.getByRole('header', { name: 'Settings' })).toBeTruthy();
});

it('lets somebody who cannot unlock it sign out', async () => {
  await saveSettings('user-a', { ...NO_SETTINGS, locked: true });
  jest.mocked(authenticateAsync).mockResolvedValue({ success: false, error: 'lockout' });
  await renderApp();
  await press('Sign out');
  expect(screen).toHavePathname('/welcome');
  expect(fake.session).toBeNull();
});

it('keeps the reminder going while they are signed in, and their settings for the next time', async () => {
  const mine = { ...NO_SETTINGS, amountsHidden: true, reminder: SUNDAY };
  await saveSettings('user-a', mine);
  await renderApp();
  expect(schedule).toHaveBeenCalledTimes(1);
  cancel.mockClear();
  await signOutFromHome();
  expect(cancel).toHaveBeenCalled();
  expect(amountsHidden.read()).toBe(false);
  expect(await readSettings('user-a')).toEqual(mine);
});

it('opens the upload from the reminder, also when that opened the app', async () => {
  lastResponse.mockReturnValue({
    notification: { request: { identifier: 'weekly-reminder' } },
  } as never);
  await renderApp();
  expect(screen).toHavePathname('/upload');
  expect(Notifications.clearLastNotificationResponse).toHaveBeenCalled();
});
