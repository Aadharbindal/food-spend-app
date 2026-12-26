import './testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render } from '@testing-library/react-native';
import type { ReactNode } from 'react';

import { PENDING_CONSENT_KEY } from '@/features/consent/pendingConsent';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';
import { disk } from '@/lib/testing/fakeFiles';

import { AuthGateProvider, useAuthGate, type AuthGate } from './AuthGate';
import { fake } from './testing/fakeSupabase';

jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);

const ORDERS = ['orders'];
const flush = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 20)));

/** The gate around an app that already shows the rows of `user-a`. */
async function openWithRows(inside: ReactNode = null): Promise<QueryClient> {
  const client = new QueryClient();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
  await render(
    <QueryClientProvider client={client}>
      <AuthGateProvider>{inside}</AuthGateProvider>
    </QueryClientProvider>,
  );
  await flush();
  client.setQueryData(ORDERS, ['a row of user-a']);
  return client;
}

beforeEach(async () => {
  fake.reset();
  disk.reset();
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

  let gate: AuthGate | null = null;
  function Gate() {
    gate = useAuthGate();
    return null;
  }
  const OPENED_PDF = 'file://cache/original-pdf/1/invoice.pdf';
  const EXPORT = 'file://cache/data-export/1/spendish-data.json';
  /** The app is open, and an invoice was looked at and the data exported in it. */
  async function openWithFiles(): Promise<QueryClient> {
    const client = await openWithRows(<Gate />);
    disk.put(OPENED_PDF, '%PDF-1.7');
    disk.put(EXPORT, '{}');
    return client;
  }

  it.each([
    ['"Sign out"', () => gate?.signOut()],
    ['a session that ends by itself', () => fake.endSession()],
    ['another user who signs in', () => fake.signIn('user-b')],
  ])('%s deletes the opened PDF and the export file', async (_, leave) => {
    const client = await openWithFiles();
    await act(async () => leave());
    await flush();
    expect(disk.under('file://cache/')).toEqual([]);
    client.clear();
  });

  it('but a renewed session of the same user keeps them', async () => {
    const client = await openWithFiles();
    await act(() => fake.signIn('user-a'));
    await flush();
    expect(disk.under('file://cache/')).toEqual([OPENED_PDF, EXPORT]);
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

it('the app’s screens stay open through every render of a consent that goes through late', async () => {
  const answers = [
    () => Promise.reject(new TypeError('Network request failed')),
    () =>
      Promise.resolve(
        Response.json({ consent_version: NOTICE.version, consented_at: '2026-12-25T10:00:00Z' }),
      ),
  ];
  globalThis.fetch = jest.fn(() => answers.shift()?.()) as unknown as typeof fetch;
  const seen: AuthGate[] = [];
  function Probe() {
    seen.push(useAuthGate());
    return null;
  }
  const client = await openWithRows(<Probe />);
  await act(() => void appGate.requireConsent());
  await act(() => seen.at(-1)?.agree());
  expect(seen.at(-1)?.phase).toBe('consentFailed');

  // Without `act`, which would join renders that are separate on a phone.
  const before = seen.length;
  const environment = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
  environment.IS_REACT_ACT_ENVIRONMENT = false;
  await seen.at(-1)?.retryConsent();
  await new Promise<void>((resolve) => setTimeout(resolve, 50));
  environment.IS_REACT_ACT_ENVIRONMENT = true;

  expect(seen.at(-1)?.phase).toBe('ready');
  expect(seen.slice(before).map(({ mainOpen }) => mainOpen)).not.toContain(false);
  client.clear();
});
