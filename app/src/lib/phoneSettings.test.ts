import { secureItems } from '@/features/auth/testing/fakeSecureStore';

import { NO_SETTINGS, forgetSettings, readSettings, saveSettings } from './phoneSettings';

jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);

beforeEach(() => secureItems.clear());

const KEPT = {
  locked: true,
  amountsHidden: true,
  reminder: { weekday: 0, hour: 19, minute: 30 },
  reminderAmounts: true,
};

it('keeps the settings of one account', async () => {
  expect(await readSettings('user-a')).toEqual(NO_SETTINGS);
  await saveSettings('user-a', KEPT);
  expect(await readSettings('user-a')).toEqual(KEPT);
  expect(await readSettings('user-b')).toEqual(NO_SETTINGS);
  await forgetSettings();
  expect(await readSettings('user-a')).toEqual(NO_SETTINGS);
});

it('loses only the part that makes no sense', async () => {
  const [key] = await saveSettings('user-a', KEPT).then(() => [...secureItems.keys()]);
  secureItems.set(
    key ?? '',
    JSON.stringify({ userId: 'user-a', settings: { ...KEPT, reminder: { weekday: 9 } } }),
  );
  expect(await readSettings('user-a')).toEqual({ ...KEPT, reminder: null });
});

it('shows no amounts for settings kept before that could be asked', async () => {
  const [key] = await saveSettings('user-a', KEPT).then(() => [...secureItems.keys()]);
  const settings = { ...KEPT, reminderAmounts: undefined };
  secureItems.set(key ?? '', JSON.stringify({ userId: 'user-a', settings }));
  expect(await readSettings('user-a')).toEqual({ ...KEPT, reminderAmounts: false });
});
