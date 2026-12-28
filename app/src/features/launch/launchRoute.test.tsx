/** What the root layout tells the opening film: the splash screen goes by it. */
import '@/features/auth/testing/appMocks';

import { screen } from '@testing-library/react-native';
import * as SecureStore from 'expo-secure-store';

import { renderApp, settle } from '@/features/auth/testing/renderApp';

import { LaunchFilm } from './LaunchFilm';

const ready = () => jest.mocked(LaunchFilm).mock.lastCall?.[0].ready;

it('is ready only once the app knows which screen to open, with that screen in place', async () => {
  let answer = () => undefined as void;
  const read = jest
    .spyOn(SecureStore, 'getItemAsync')
    .mockReturnValue(new Promise((resolve) => (answer = () => resolve(null))));
  await renderApp();
  expect(ready()).toBe(false);
  expect(screen.queryByRole('button')).toBeNull();

  answer();
  read.mockRestore();
  await settle();
  expect(ready()).toBe(true);
  expect(screen.getByRole('button', { name: 'Create account' })).toBeTruthy();
});
