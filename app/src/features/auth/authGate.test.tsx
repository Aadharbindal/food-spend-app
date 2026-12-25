import './testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render } from '@testing-library/react-native';

import { PENDING_CONSENT_KEY } from '@/features/consent/pendingConsent';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';

import { AuthGateProvider } from './AuthGate';
import { fake } from './testing/fakeSupabase';

const ORDERS = ['orders'];
const flush = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 20)));

/** The gate around an app that already shows the rows of `user-a`. */
async function openWithRows(): Promise<QueryClient> {
  const client = new QueryClient();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
  await render(
    <QueryClientProvider client={client}>
      <AuthGateProvider>{null}</AuthGateProvider>
    </QueryClientProvider>,
  );
  await flush();
  client.setQueryData(ORDERS, ['a row of user-a']);
  return client;
}

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  await AsyncStorage.clear();
});

describe('nothing of the last user stays on the phone', () => {
  it('after signing out: no cached rows and no pending consent', async () => {
    const client = await openWithRows();
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, '{}');
    await act(() => fake.endSession());
    await flush();
    expect(client.getQueryData(ORDERS)).toBeUndefined();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();
    client.clear();
  });

  it('after another user signs in without a sign-out in between', async () => {
    const client = await openWithRows();
    await act(() => fake.signIn('user-b'));
    await flush();
    expect(client.getQueryData(ORDERS)).toBeUndefined();
    client.clear();
  });

  it('but a renewed session of the same user keeps the rows', async () => {
    const client = await openWithRows();
    await act(() => fake.signIn('user-a'));
    await flush();
    expect(client.getQueryData(ORDERS)).toEqual(['a row of user-a']);
    client.clear();
  });
});
