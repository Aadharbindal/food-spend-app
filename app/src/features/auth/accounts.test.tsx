/** Signing up, logging in and passwords, in the app's real routes. */
import './testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { AuthApiError, AuthRetryableFetchError } from '@supabase/supabase-js';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { BackHandler, TextInput } from 'react-native';

import { PENDING_CONSENT_KEY } from '@/features/consent/pendingConsent';
import { appGate } from '@/lib/appGate';
import { readBudget, saveBudget } from '@/lib/budget';
import { NOTICE } from '@/lib/notice';
import { sampleMode } from '@/lib/sampleMode';

import { AuthGateProvider, useAuthGate, type AuthGate } from './AuthGate';
import { secureItems } from './testing/fakeSecureStore';
import { fake, NAME_KEY } from './testing/fakeSupabase';
import { typedEmail } from './typedEmail';
import {
  agree,
  passGreeting,
  press,
  renderApp,
  settle,
  signOutFromHome,
} from './testing/renderApp';

const PASSWORD = 'plates-and-bowls';
const EMAIL = 'user-a@example.com';

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  typedEmail.forget();
  sampleMode.end();
  await AsyncStorage.clear();
  fake.acceptedVersion(NOTICE.version);
});

const type = (label: string, text: string) =>
  fireEvent.changeText(screen.getByLabelText(label), text);
const isDisabled = (name: string) =>
  screen.getByRole('button', { name }).props.accessibilityState.disabled;

/** The right code: the service opens a session, as the real one does. */
async function enterRightCode(): Promise<void> {
  fake.verifyOtp.mockImplementation(() => {
    fake.signIn('user-a');
    return Promise.resolve({ data: {}, error: null });
  });
  await type('6-digit code', '482916');
  await settle();
}

async function signUpToPassword(): Promise<void> {
  fake.hasPassword = false;
  fake.nameAsked = false;
  fake.accountAge = 0;
  await renderApp();
  await press('Create account');
  await agree();
  await type('Email', EMAIL);
  await press('Email me a code');
  await AsyncStorage.removeItem(PENDING_CONSENT_KEY); // Nothing answers it here.
  await enterRightCode();
}

async function openLogIn(): Promise<void> {
  await renderApp();
  await press('Log in');
}

describe('signing up', () => {
  it('asks for a name and a password after the code, then opens Home', async () => {
    await signUpToPassword();
    expect(screen.getByRole('header', { name: 'Almost there' })).toBeTruthy();
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    expect(screen.getByRole('header', { name: 'Almost there' })).toBeTruthy();

    await type('First name', ' Ravi ');
    await type('Password', 'password1');
    expect(screen.getByLabelText('8 or more characters, done')).toBeTruthy();
    expect(screen.getByLabelText('Not one that is easy to guess, not yet')).toBeTruthy();
    expect(isDisabled('Create account')).toBe(true);
    await type('Password', PASSWORD);
    await press('Create account');
    expect(fake.updateUser).toHaveBeenCalledWith({
      password: PASSWORD,
      data: { password_set: true },
    });
    expect(screen.getByRole('header', { name: 'You’re in' })).toBeTruthy();
    await passGreeting();
    expect(screen).toHavePathname('/');
    expect(screen.queryByText('What should we call you?')).toBeNull();
    expect(JSON.parse(secureItems.get(NAME_KEY) ?? '')).toEqual({ userId: 'user-a', name: 'Ravi' });
  });

  it('does not ask for the name again when it was left out', async () => {
    await signUpToPassword();
    await type('Password', PASSWORD);
    await press('Create account');
    await passGreeting();
    expect(screen.getByRole('tab', { name: 'Home' })).toBeTruthy();
  });

  it('shows the password only when asked', async () => {
    await signUpToPassword();
    expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(true);
    await press('Show password');
    expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(false);
    await press('Hide password');
    expect(screen.getByLabelText('Password').props.secureTextEntry).toBe(true);
  });

  it('with an account that is already whole only logs in', async () => {
    await renderApp();
    await press('Create account');
    await agree();
    await type('Email', EMAIL);
    await press('Email me a code');
    await AsyncStorage.removeItem(PENDING_CONSENT_KEY);
    await enterRightCode();
    expect(screen.getByRole('header', { name: 'You’re in' })).toBeTruthy();
  });

  it('is never a dead end: a password that cannot be kept can wait', async () => {
    fake.updateUser.mockResolvedValue({ error: new AuthRetryableFetchError('no', 503) });
    await signUpToPassword();
    expect(screen.queryByRole('button', { name: 'Do this later' })).toBeNull();
    await type('Password', PASSWORD);
    await press('Create account');
    expect(screen.getByText(/^Something went wrong/)).toBeTruthy();
    await press('Do this later');
    await passGreeting();
    expect(screen).toHavePathname('/');
  });

  it('takes a password for chosen whose answer was lost', async () => {
    fake.updateUser
      .mockResolvedValueOnce({ error: new AuthRetryableFetchError('failed', 0) })
      .mockResolvedValueOnce({ error: new AuthApiError('no', 422, 'same_password') });
    await signUpToPassword();
    await type('Password', PASSWORD);
    await press('Create account');
    expect(screen.getByText('Offline. Connect to go on.')).toBeTruthy();
    await press('Create account');
    expect(screen.getByRole('header', { name: 'You’re in' })).toBeTruthy();
  });

  it('left before the password, the app opens signed in', async () => {
    await signUpToPassword();
    await screen.unmount();
    await renderApp();
    expect(screen).toHavePathname('/');
    // It asks for the name that was not given, as the account is new.
    expect(screen.getByRole('header', { name: 'What should we call you?' })).toBeTruthy();
  });
});

describe('logging in', () => {
  it('goes from the password straight to Home, with the name still there', async () => {
    fake.signInWithPassword.mockImplementation(() => {
      fake.signIn('user-a');
      return Promise.resolve({ data: {}, error: null });
    });
    await openLogIn();
    expect(isDisabled('Log in')).toBe(true);
    await type('Email', ` ${EMAIL} `);
    await type('Password', PASSWORD);
    await press('Log in');
    expect(fake.signInWithPassword).toHaveBeenCalledWith({ email: EMAIL, password: PASSWORD });
    expect(screen.getByText(`Signed in as ${EMAIL}`)).toBeTruthy();
    await passGreeting();
    await settle();
    expect(screen).toHavePathname('/');
    expect(screen.getByRole('tab', { name: 'Home' })).toBeTruthy();
  });

  it('never asks an old account for its name', async () => {
    fake.nameAsked = false;
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByRole('tab', { name: 'Home' })).toBeTruthy();
  });

  it('says that the two do not match, until something is changed', async () => {
    fake.signInWithPassword.mockResolvedValue({
      error: new AuthApiError('no', 400, 'invalid_credentials'),
    });
    await openLogIn();
    await type('Email', EMAIL);
    await type('Password', 'wrong');
    await press('Log in');
    expect(screen.getByText('That email or password isn’t right.')).toBeTruthy();
    expect(screen.getByLabelText('Password').props.value).toBe('wrong');
    await type('Password', 'wrong again');
    expect(screen.queryByText(/isn’t right/)).toBeNull();
  });

  it('works with a code instead, and never makes an account', async () => {
    fake.hasPassword = false;
    await openLogIn();
    await press('Use a code instead');
    expect(screen.getByText(/^That email address doesn’t look right/)).toBeTruthy();
    await type('Email', EMAIL);
    await press('Use a code instead');
    expect(fake.signInWithOtp).toHaveBeenCalledWith({
      email: EMAIL,
      options: { shouldCreateUser: false },
    });
    await enterRightCode();
    // An account from before there were passwords: it can get one in Settings.
    expect(screen.getByRole('header', { name: 'You’re in' })).toBeTruthy();
  });

  it('says when an address has no account', async () => {
    fake.signInWithOtp.mockResolvedValue({ error: new AuthApiError('no', 422, 'otp_disabled') });
    await openLogIn();
    await type('Email', EMAIL);
    await press('Use a code instead');
    expect(screen.getByText('No account uses this email. Check it, or create one.')).toBeTruthy();
  });

  it('leads to signing up by way of what we keep, and back to the start', async () => {
    await openLogIn();
    await press('New here? Create account', 'link');
    expect(screen).toHavePathname('/consent');
    await agree();
    await press('Have an account? Log in', 'link');
    expect(screen).toHavePathname('/log-in');
    await press('Back');
    expect(screen).toHavePathname('/welcome');
  });

  it('after signing out needs no sign-up step', async () => {
    fake.restoreSession('user-a');
    await renderApp();
    await signOutFromHome();
    await press('Log in');
    expect(screen.getByRole('header', { name: 'Welcome back' })).toBeTruthy();
    expect(secureItems.has(NAME_KEY)).toBe(true);
  });
});

describe('a forgotten password', () => {
  async function resetToPassword(): Promise<void> {
    await openLogIn();
    await type('Email', EMAIL);
    await press('Forgot password?', 'link');
    // The address typed before is there already.
    expect(screen.getByLabelText('Email').props.value).toBe(EMAIL);
    await press('Email me a code');
    await enterRightCode();
  }

  it('is replaced after a code, also when the account has one', async () => {
    await resetToPassword();
    expect(screen.getByRole('header', { name: 'Choose a new password' })).toBeTruthy();
    expect(screen.queryByLabelText('First name')).toBeNull();
    await type('New password', PASSWORD);
    await press('Save and log in');
    await passGreeting();
    expect(screen).toHavePathname('/');
  });

  it('cannot be the old one', async () => {
    fake.updateUser.mockResolvedValue({ error: new AuthApiError('no', 422, 'same_password') });
    await resetToPassword();
    await type('New password', PASSWORD);
    await press('Save and log in');
    expect(screen.getByText('You already use this password. Choose another one.')).toBeTruthy();
  });

  it('asks again after another reset of the same user', async () => {
    await resetToPassword();
    await type('New password', PASSWORD);
    await press('Save and log in');
    await passGreeting();
    await signOutFromHome();
    await press('Log in');
    await press('Forgot password?', 'link');
    await type('Email', EMAIL);
    await press('Email me a code');
    await enterRightCode();
    expect(screen.getByRole('header', { name: 'Choose a new password' })).toBeTruthy();
  });

  it('keeps the phone’s Back from leaving the password step', async () => {
    const listen = jest.spyOn(BackHandler, 'addEventListener');
    await resetToPassword();
    const onBack = listen.mock.calls.at(-1)?.[1] as () => boolean;
    await act(async () => void expect(onBack()).toBe(true));
    expect(screen.getByRole('header', { name: 'Choose a new password' })).toBeTruthy();
    listen.mockRestore();
  });

  it('opens on its code step again after Android closed the app', async () => {
    await openLogIn();
    await press('Forgot password?', 'link');
    await type('Email', EMAIL);
    await press('Email me a code');
    await screen.unmount();
    await renderApp();
    expect(screen).toHavePathname('/forgot-password');
    expect(screen.getByLabelText('6-digit code')).toBeTruthy();
  });
});

describe('a password in Settings', () => {
  async function openPassword(name: string): Promise<void> {
    fake.restoreSession('user-a');
    await renderApp();
    await press('Account', 'tab');
    await press('Settings');
    await press(name);
  }

  it('can be set by an account without one, after a code', async () => {
    fake.hasPassword = false;
    await openPassword('Set a password');
    expect(screen).toHavePathname('/password');
    await press('Email me a code');
    expect(fake.signInWithOtp).toHaveBeenCalledWith({
      email: EMAIL,
      options: { shouldCreateUser: false },
    });
    await enterRightCode();
    await type('New password', PASSWORD);
    await press('Save password');
    expect(screen).toHavePathname('/settings');
    expect(screen.getByRole('button', { name: 'Change password' })).toBeTruthy();
  });

  it('is changed the same way, and the app stays open under it', async () => {
    await openPassword('Change password');
    await press('Email me a code');
    await enterRightCode();
    expect(screen.queryByText('You’re in')).toBeNull();
    expect(screen.getByRole('header', { name: 'Change password' })).toBeTruthy();
    await press('Back');
    expect(screen).toHavePathname('/settings');
    expect(fake.updateUser).not.toHaveBeenCalled();
  });
});

describe('looking around with sample orders', () => {
  async function openSample(): Promise<void> {
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeTruthy();
    await press('Look around with sample orders');
  }

  it('shows them as samples on every tab, and nothing can be done to one', async () => {
    await openSample();
    const banner = { name: 'Sample orders, not yours. Add mine' };
    expect(screen.getByRole('button', banner)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /your monthly budget/ })).toBeNull();
    const [order] = screen.getAllByRole('button', { name: /^Lucknow Handi, / });
    if (order) await fireEvent.press(order);
    await settle();
    expect(screen).toHavePathname(expect.stringMatching(/^\/order\//));
    expect(screen.getByRole('button', banner)).toBeTruthy();
    expect(screen.getByRole('header', { name: 'The bill' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Delete this order' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Correct a value' })).toBeNull();
  });

  it('ends once the user adds their own', async () => {
    await openSample();
    await press('Sample orders, not yours. Add mine');
    expect(screen).toHavePathname('/upload');
    await press('Close');
    expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeTruthy();
  });

  it('ends with the sign-out', async () => {
    await openSample();
    await signOutFromHome();
    await screen.unmount();
    fake.restoreSession('user-b');
    await renderApp();
    expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeTruthy();
  });
});

it('nothing of a deleted account stays on the phone', async () => {
  let gate: AuthGate | null = null;
  await saveBudget('user-a', 900000);
  const Probe = () => ((gate = useAuthGate()), null);
  fake.restoreSession('user-a');
  await render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthGateProvider>
        <Probe />
      </AuthGateProvider>
    </QueryClientProvider>,
  );
  await settle();
  await act(async () => void (await gate?.signOut({ deleted: true })));
  expect(secureItems.has(NAME_KEY)).toBe(false);
  await expect(readBudget('user-a')).resolves.toBeUndefined();
});

describe('the keyboard’s "next"', () => {
  // Jest's fields share one focus, which only counts.
  const { focus } = TextInput.prototype as unknown as { focus: jest.Mock };

  it('leads from the email to the password when logging in', async () => {
    await openLogIn();
    focus.mockClear();
    await fireEvent(screen.getByLabelText('Email'), 'submitEditing');
    expect(focus).toHaveBeenCalledTimes(1);
  });

  it('leads from the name to the password when signing up', async () => {
    await signUpToPassword();
    focus.mockClear();
    await fireEvent(screen.getByLabelText('First name'), 'submitEditing');
    expect(focus).toHaveBeenCalledTimes(1);
  });
});

describe('after a session that ended by itself', () => {
  const ENDED = /You’ve been signed out/;

  beforeEach(async () => {
    fake.restoreSession('user-a');
    await renderApp();
    await act(() => fake.endSession());
    await settle();
    expect(screen.getByText(ENDED)).toBeTruthy();
  });

  it('the code step no longer says so', async () => {
    await type('Email', EMAIL);
    await press('Use a code instead');
    expect(screen.getByLabelText('6-digit code')).toBeTruthy();
    expect(screen.queryByText(ENDED)).toBeNull();
  });

  it('nor does signing up', async () => {
    await press('New here? Create account', 'link');
    await agree();
    expect(screen).toHavePathname('/sign-up');
    expect(screen.queryByText(ENDED)).toBeNull();
  });
});
