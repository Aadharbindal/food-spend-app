/**
 * Renders the app's real routes (src/app) in a router test. The test file mocks the Supabase
 * client with `fakeSupabase` and the drawn visuals with nothing.
 */
import { act, fireEvent, screen } from '@testing-library/react-native';
import { renderRouter } from 'expo-router/testing-library';

import { tokens } from '@/ui/tokens';

export async function renderApp(initialUrl = '/') {
  const app = await renderRouter('./src/app', { initialUrl });
  // One read waits for another: the gate's, then the user's name, then the orders of the tabs.
  for (let read = 0; read < 4; read += 1) await settle();
  return app;
}

/** Lets pending promises (storage, the fake session, fetch) run and React catch up. */
export async function settle(): Promise<void> {
  await act(async () => {
    for (let turn = 0; turn < 20; turn += 1) await Promise.resolve();
    await jest.advanceTimersByTimeAsync(50);
  });
}

/** Lets "You're in" go by, which a new sign-in shows before the app opens. */
export async function passGreeting(): Promise<void> {
  await act(() => jest.advanceTimersByTimeAsync(tokens.motion.signedIn.longest));
  await settle();
}

export async function press(name: string, role: 'button' | 'checkbox' | 'link' | 'tab' = 'button') {
  await fireEvent.press(screen.getByRole(role, { name }));
  await settle();
}

/** Goes to the upload; an empty page offers it twice, on the page and as the menu's "+". */
export async function openUpload(): Promise<void> {
  const [add] = screen.getAllByRole('button', { name: 'Add invoices' });
  if (add) await fireEvent.press(add);
  await settle();
}

/** Signs out the way a user does it from Home. */
export async function signOutFromHome(): Promise<void> {
  await press('Account', 'tab');
  await press('Settings');
  await press('Sign out');
}

/** Ticks both boxes and agrees: the consent form in either place it appears. */
export async function agree(): Promise<void> {
  await press('I am 18 or older', 'checkbox');
  await press('I have read the notice and I agree', 'checkbox');
  await press('Agree and continue');
}
