import './testing/appMocks';

import { GoogleSignin } from '@react-native-google-signin/google-signin';
import { screen } from '@testing-library/react-native';

import { appGate } from '@/lib/appGate';
import { fake } from './testing/fakeSupabase';
import { agree, press, renderApp } from './testing/renderApp';

// The one setting that differs from the other route tests.
jest.mock('@/lib/config', () => {
  const { config } = jest.requireActual<typeof import('@/lib/config')>('@/lib/config');
  return { config: { ...config, googleWebClientId: 'web-client.apps.googleusercontent.com' } };
});

const google = jest.mocked(GoogleSignin);

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  await renderApp();
  await press('Get started');
  await agree();
});

it('is offered above the email way when a client id is set', () => {
  expect(screen.getByText('or with email')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeTruthy();
});

it('says that it failed and offers both ways again', async () => {
  google.signIn.mockRejectedValueOnce(new Error('DEVELOPER_ERROR'));
  await press('Continue with Google');
  expect(screen.getByText(/^Couldn’t sign in with Google/)).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Try Google again' })).toBeTruthy();
});

it('a closed sheet leaves the screen as it was', async () => {
  google.signIn.mockResolvedValueOnce({ type: 'cancelled', data: null });
  await press('Continue with Google');
  expect(screen.queryByText(/^Couldn’t sign in/)).toBeNull();
  expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeTruthy();
});
