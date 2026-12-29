import '@/features/auth/testing/appMocks';

import { screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';

import { fractionRead } from './NoticeScreen';

beforeEach(() => {
  fake.reset();
  appGate.reset();
});

it('opens from the consent before anyone is signed in, and goes back to it', async () => {
  await renderApp('/welcome');
  await press('Create account');
  await press('I am 18 or older', 'checkbox');
  await press('Read the full privacy notice', 'link');
  expect(screen).toHavePathname('/notice');
  expect(screen.getAllByRole('header').length).toBeGreaterThan(3);

  await press('Back');
  expect(screen).toHavePathname('/consent');
  const adult = screen.getByRole('checkbox', { name: 'I am 18 or older' });
  expect(adult.props.accessibilityState.checked).toBe(true);
});

it('leads to the start when the app was opened on it', async () => {
  await renderApp('/notice');
  expect(router.canGoBack()).toBe(false);
  await press('Back');
  expect(screen).toHavePathname('/welcome');
});

it.each([
  ['at the top', 0, 3000, 0],
  ['half way', 1000, 3000, 0.5],
  ['pulled past the end', 2100, 3000, 1],
  ['when all of it fits the screen', 0, 900, 1],
])('counts how much was read %s', (_, y, height, expected) => {
  expect(
    fractionRead({
      contentOffset: { y },
      contentSize: { height },
      layoutMeasurement: { height: 1000 },
    }),
  ).toBe(expected);
});
