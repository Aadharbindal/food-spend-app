/** The app's real routes around Home, for a user without orders. */
import '@/features/auth/testing/appMocks';

import { act, screen } from '@testing-library/react-native';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp, settle } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';
import { mockAppState } from '@/lib/testing/appState';

beforeEach(() => {
  fake.reset();
  appGate.reset();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
});

afterEach(() => jest.restoreAllMocks());

it('reads the orders again when the user comes back to the app', async () => {
  const app = mockAppState();
  await renderApp();
  const before = fake.orderReads;
  await act(async () => app.change('background'));
  await act(async () => app.change('active'));
  await settle();
  expect(fake.orderReads).toBe(before + 1);
});

it('a token refresh reads again only what had failed', async () => {
  await renderApp();
  const before = fake.orderReads;
  await act(() => fake.refreshToken('user-a'));
  await settle();
  expect(fake.orderReads).toBe(before);
});

it('Home leads to the upload screen and back', async () => {
  await renderApp();
  expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeTruthy();
  await press('Upload invoices');
  expect(screen).toHavePathname('/upload');
  await press('Close');
  expect(screen).toHavePathname('/');
});

it('a link that names no order says so, and leads home', async () => {
  await renderApp('/order/not-an-order');
  expect(screen.getByRole('header', { name: 'This order is no longer here' })).toBeTruthy();
  await press('Back to orders');
  expect(screen).toHavePathname('/');
});

it.each(['/dish', '/dish?dish=biryani'])('%s without such a dish says so', async (link) => {
  await renderApp(link);
  expect(screen.getByRole('header', { name: 'This dish is no longer here' })).toBeTruthy();
});
