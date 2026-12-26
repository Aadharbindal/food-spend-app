import './testing/appMocks';

import { fireEvent, render, screen } from '@testing-library/react-native';
import { Linking } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { UpdateRequiredScreen } from './UpdateRequiredScreen';

// The package comes from app.config.ts, which a build embeds and Jest does not.
jest.mock('expo-constants', () => {
  const actual = jest.requireActual<typeof import('expo-constants')>('expo-constants');
  return {
    ...actual,
    __esModule: true,
    default: { ...actual.default, expoConfig: { android: { package: 'app.spendish.dev' } } },
  };
});

// What a signed-in user can do here is tested on the real routes (settingsScreen.test.tsx).
jest.mock('./AuthGate', () => ({
  useAuthGate: () => ({ signedIn: false, accountDeleted: false }),
}));

const METRICS = {
  frame: { x: 0, y: 0, width: 360, height: 792 },
  insets: { top: 0, left: 0, right: 0, bottom: 0 },
};
const openURL = jest.spyOn(Linking, 'openURL');
const update = () => fireEvent.press(screen.getByRole('button', { name: 'Update on Google Play' }));

beforeEach(async () => {
  openURL.mockReset().mockResolvedValue(undefined);
  await render(
    <SafeAreaProvider initialMetrics={METRICS}>
      <UpdateRequiredScreen />
    </SafeAreaProvider>,
  );
});

it('opens this app in the Play Store', async () => {
  await update();
  expect(openURL.mock.calls).toEqual([['market://details?id=app.spendish.dev']]);
});

it('opens the website on a phone without the Play Store', async () => {
  openURL.mockRejectedValueOnce(new Error('no activity'));
  await update();
  expect(openURL).toHaveBeenLastCalledWith(
    'https://play.google.com/store/apps/details?id=app.spendish.dev',
  );
});

it('says so when neither opens', async () => {
  openURL.mockRejectedValue(new Error('no activity'));
  await update();
  expect(await screen.findByText(/^Google Play couldn’t be opened/)).toBeTruthy();
});
