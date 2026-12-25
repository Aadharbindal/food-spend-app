import './testing/appMocks';

import { GoogleSignin } from '@react-native-google-signin/google-signin';
import { act, screen } from '@testing-library/react-native';

import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';

import { fake } from './testing/fakeSupabase';
import { agree, press, renderApp, settle } from './testing/renderApp';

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

describe('forgets the Google account whenever a user leaves', () => {
  beforeEach(async () => {
    fake.acceptedVersion(NOTICE.version);
    await act(() => fake.signIn('user-a'));
    await settle();
    google.signOut.mockClear();
  });

  it('by "Sign out", also when the service cannot be reached', async () => {
    fake.signOut.mockReturnValue(new Promise(() => undefined));
    await press('Sign out');
    expect(google.signOut).toHaveBeenCalledTimes(1);
    expect(screen).toHavePathname('/welcome');
  });

  it('when the session ends by itself', async () => {
    await act(() => fake.endSession());
    await settle();
    expect(google.signOut).toHaveBeenCalledTimes(1);
  });

  it('when another user takes over', async () => {
    await act(() => fake.signIn('user-b'));
    await settle();
    expect(google.signOut).toHaveBeenCalledTimes(1);
  });
});
