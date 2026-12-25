/** The app's real routes around Home, for a user without orders. */
import '@/features/auth/testing/appMocks';

import { screen } from '@testing-library/react-native';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';

beforeEach(() => {
  fake.reset();
  appGate.reset();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
});

it('Home leads to the upload screen and back', async () => {
  await renderApp();
  expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeTruthy();
  await press('Upload invoices');
  expect(screen).toHavePathname('/upload');
  await press('Back to your orders');
  expect(screen).toHavePathname('/');
});

it('a link that names no order says so, and leads home', async () => {
  await renderApp('/order/not-an-order');
  expect(screen.getByRole('header', { name: 'This order is no longer here' })).toBeTruthy();
  await press('Back to orders');
  expect(screen).toHavePathname('/');
});
