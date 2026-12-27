/** The open-source licences, on the app's real routes. */
import '@/features/auth/testing/appMocks';

import { screen } from '@testing-library/react-native';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp } from '@/features/auth/testing/renderApp';
import { NOTICE } from '@/lib/notice';

jest.mock('@/lib/licences.json', () => ({
  packages: [
    { name: 'Geist', version: '', licence: 'OFL-1.1', text: 1 },
    { name: 'zod', version: '4.1.0', licence: 'MIT', text: 0 },
  ],
  texts: ['The text of MIT', 'The text of the OFL'],
}));

beforeEach(() => {
  fake.reset();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
});

it('lists the packages from Settings, opens one text, and goes back a step at a time', async () => {
  await renderApp('/settings');
  await press('Open-source licences');
  expect(screen).toHavePathname('/licences');
  expect(screen.getByRole('header', { name: 'Open-source licences' })).toBeTruthy();

  await press('zod, 4.1.0 · MIT');
  expect(screen.getByRole('header', { name: 'zod' })).toBeTruthy();
  expect(screen.getByText('The text of MIT')).toBeTruthy();
  expect(screen.queryByText('The text of the OFL')).toBeNull();

  await press('Back');
  await press('Geist, OFL-1.1');
  expect(screen.getByText('The text of the OFL')).toBeTruthy();
  await press('Back');
  await press('Back');
  expect(screen).toHavePathname('/settings');
});

it('shows the list for a name it does not know', async () => {
  await renderApp('/licences?of=nothing');
  expect(screen.getByRole('header', { name: 'Open-source licences' })).toBeTruthy();
});
