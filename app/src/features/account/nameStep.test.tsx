/** The question for the name, and the menu, in the app's real routes. */
import '@/features/auth/testing/appMocks';

import { fireEvent, screen } from '@testing-library/react-native';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';
import { fake, NAME_KEY } from '@/features/auth/testing/fakeSupabase';
import {
  openUpload,
  press,
  renderApp,
  settle,
  signOutFromHome,
} from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';

const QUESTION = 'What should we call you?';

beforeEach(() => {
  fake.reset();
  appGate.reset();
  fake.nameAsked = false;
  fake.accountAge = 0;
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
});
afterEach(() => jest.restoreAllMocks());

it('asks a new user for a name before the tabs, and keeps it on the phone', async () => {
  await renderApp();
  expect(screen.getByRole('header', { name: QUESTION })).toBeOnTheScreen();
  expect(screen.queryByRole('tab', { name: 'Home' })).toBeNull();
  await fireEvent.changeText(screen.getByLabelText('Your name'), 'Ravi');
  expect(screen.getByRole('header', { name: 'Nice to meet you, Ravi' })).toBeOnTheScreen();
  await press('Continue');
  await press('Account', 'tab');
  expect(screen.getByRole('header', { name: 'Ravi' })).toBeOnTheScreen();
  expect(JSON.parse(secureItems.get(NAME_KEY) ?? '')).toEqual({ userId: 'user-a', name: 'Ravi' });
  await screen.unmount();
  await renderApp();
  expect(screen.queryByText(QUESTION)).toBeNull();
});

it('does not ask again once skipped, and uses the email', async () => {
  await renderApp();
  await press('Skip for now');
  await press('Account', 'tab');
  expect(screen.getByRole('header', { name: 'Your account' })).toBeOnTheScreen();
  expect(screen.getByText('user-a@example.com')).toBeOnTheScreen();
  await screen.unmount();
  await renderApp();
  expect(screen.queryByText(QUESTION)).toBeNull();
});

it('keeps the name on the phone for when they come back', async () => {
  await renderApp();
  await fireEvent.changeText(screen.getByLabelText('Your name'), 'Ravi');
  await press('Continue');
  await signOutFromHome();
  expect(JSON.parse(secureItems.get(NAME_KEY) ?? '')).toEqual({ userId: 'user-a', name: 'Ravi' });
});

it('opens the app when the phone cannot read the name', async () => {
  const read = secureItems.get.bind(secureItems);
  jest.spyOn(secureItems, 'get').mockImplementation((key) => {
    if (key === NAME_KEY) throw new Error('broken');
    return read(key);
  });
  await renderApp();
  expect(screen.getByRole('tab', { name: 'Home' })).toBeOnTheScreen();
});

it('goes from tab to tab', async () => {
  fake.nameAsked = true;
  fake.restoreSession('user-a');
  await renderApp();
  await press('Orders', 'tab');
  expect(screen).toHavePathname('/orders');
  expect(screen.getByRole('tab', { name: 'Orders' })).toBeSelected();
  await press('Insights', 'tab');
  expect(screen).toHavePathname('/insights');
  await openUpload();
  expect(screen).toHavePathname('/upload');
  await press('Close');
  await settle();
  expect(screen).toHavePathname('/insights');
});
