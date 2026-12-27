import './testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { AuthApiError, AuthRetryableFetchError } from '@supabase/supabase-js';
import { act, fireEvent, screen, within } from '@testing-library/react-native';
import { startActivityAsync } from 'expo-intent-launcher';
import { router } from 'expo-router';
import * as SecureStore from 'expo-secure-store';
import { BackHandler, Keyboard } from 'react-native';

import { appGate } from '@/lib/appGate';
import { NOTICE } from '@/lib/notice';
import { PENDING_CONSENT_KEY } from '@/features/consent/pendingConsent';

import { secureItems } from './testing/fakeSecureStore';
import { fake } from './testing/fakeSupabase';
import {
  agree,
  passGreeting,
  press,
  renderApp,
  settle,
  signOutFromHome,
} from './testing/renderApp';

jest.mock('expo-intent-launcher', () => ({ startActivityAsync: jest.fn(() => Promise.resolve()) }));
const startActivity = jest.mocked(startActivityAsync);

const CODE = '6-digit code';
const isDisabled = (name: string) =>
  screen.getByRole('button', { name }).props.accessibilityState.disabled;

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  await AsyncStorage.clear();
});

async function openSignIn(): Promise<void> {
  await renderApp();
  await press('Get started');
  await agree();
}

async function openCodeStep(): Promise<void> {
  await openSignIn();
  await fireEvent.changeText(screen.getByLabelText('Email'), ' user@example.com ');
  await press('Email me a code');
}

async function enterCode(code: string): Promise<void> {
  await fireEvent.changeText(screen.getByLabelText(CODE), code);
  await settle();
}

describe('the email step', () => {
  it('asks for a code only for a whole address, without the spaces around it', async () => {
    await openSignIn();
    expect(isDisabled('Email me a code')).toBe(true);
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@');
    expect(isDisabled('Email me a code')).toBe(true);
    await fireEvent.changeText(screen.getByLabelText('Email'), ' user@example.com ');
    await press('Email me a code');
    expect(fake.signInWithOtp).toHaveBeenCalledWith({ email: 'user@example.com' });
    expect(screen.getByText('Check your email')).toBeTruthy();
  });

  it('keeps the address and the keyboard while the code is sent', async () => {
    fake.signInWithOtp.mockReturnValue(new Promise(() => undefined));
    await openCodeStep();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'other@example.com');
    const field = screen.getByLabelText('Email');
    expect(field.props.value).toBe(' user@example.com ');
    expect(field.props.editable).not.toBe(false);
  });

  it('shows no Google button without a client id', async () => {
    await openSignIn();
    expect(screen.queryByText('Continue with Google')).toBeNull();
  });

  it('says it cannot reach the service and keeps what was typed', async () => {
    fake.signInWithOtp.mockResolvedValue({ error: new AuthRetryableFetchError('failed', 0) });
    await openCodeStep();
    expect(screen.getByText('Offline. Connect to sign in.')).toBeTruthy();
    expect(screen.getByLabelText('Email').props.value).toBe(' user@example.com ');
  });

  it.each([
    [
      new AuthApiError('no', 400, 'email_address_invalid'),
      /^That email address doesn’t look right/,
    ],
    [new AuthApiError('no', 429, 'over_request_rate_limit'), /^Too many tries for now/],
    [new AuthRetryableFetchError('no', 500), /^Something went wrong/],
  ])('explains %p and can send again', async (error, words) => {
    fake.signInWithOtp.mockResolvedValue({ error });
    await openCodeStep();
    expect(screen.getByText(words)).toBeTruthy();
    expect(isDisabled('Email me a code')).toBe(false);
  });
});

it('a double tap opens the next screen once', async () => {
  await renderApp();
  const button = screen.getByRole('button', { name: 'Get started' });
  await act(() => {
    button.props.onClick();
    button.props.onClick();
  });
  await settle();
  expect(screen).toHavePathname('/consent');
  await act(() => router.back());
  expect(screen).toHavePathname('/welcome');
});

describe('the code step', () => {
  /** The service takes its time over the code. Call the result: a later sign-out waits for it. */
  const checkingCode = () => {
    let answer = (_: unknown) => undefined as void;
    fake.verifyOtp.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    return () => act(async () => answer({ error: null }));
  };

  it('offers the email app until there are 6 digits, then Verify', async () => {
    const answer = checkingCode();
    await openCodeStep();
    await enterCode('12345');
    expect(screen.queryByRole('button', { name: 'Verify' })).toBeNull();
    await press('Open email app');
    expect(startActivity).toHaveBeenCalledWith(
      'android.intent.action.MAIN',
      expect.objectContaining({ category: 'android.intent.category.APP_EMAIL' }),
    );
    expect(fake.verifyOtp).not.toHaveBeenCalled();
    await enterCode('123456');
    expect(screen.queryByRole('button', { name: 'Open email app' })).toBeNull();
    expect(isDisabled('Verify')).toBe(true);
    expect(fake.verifyOtp).toHaveBeenCalledTimes(1);
    await answer();
  });

  it('says so on a phone without an email app', async () => {
    startActivity.mockRejectedValueOnce(new Error('ActivityNotFoundException'));
    await openCodeStep();
    await press('Open email app');
    expect(screen.getByText('No email app opened. Open your email yourself.')).toBeTruthy();
    await press('Open email app');
    expect(screen.queryByText(/^No email app/)).toBeNull();
  });

  it('marks the box the next digit goes in, and none once the code is whole', async () => {
    const answer = checkingCode();
    const caret = () => screen.queryByTestId('caret', { includeHiddenElements: true });
    await openCodeStep();
    expect(caret()).toBeTruthy();
    await enterCode('123456');
    expect(caret()).toBeNull();
    await answer();
  });

  it('keeps the code and the keyboard while the code is checked', async () => {
    const answer = checkingCode();
    await openCodeStep();
    await enterCode('123456');
    await enterCode('12345');
    const field = screen.getByLabelText(CODE);
    expect(field.props.value).toBe('123456');
    expect(field.props.editable).not.toBe(false);
    await answer();
  });

  it('waits for a sign-out that is still under way, or that would end the new session', async () => {
    let finish = (_: unknown) => undefined as void;
    fake.signOut.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
    await signOutFromHome();
    await act(() => jest.advanceTimersByTimeAsync(2_000));
    await press('Get started');
    await agree();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@example.com');
    await press('Email me a code');
    await enterCode('123456');
    expect(fake.verifyOtp).not.toHaveBeenCalled();
    finish({ error: null });
    await settle();
    expect(fake.verifyOtp).toHaveBeenCalledTimes(1);
  });

  it('takes a pasted code with spaces or words around it', async () => {
    const dismiss = jest.spyOn(Keyboard, 'dismiss');
    await openCodeStep();
    await enterCode('Your code: 123 456');
    expect(fake.verifyOtp).toHaveBeenCalledWith({
      email: 'user@example.com',
      token: '123456',
      type: 'email',
    });
    expect(dismiss).toHaveBeenCalledTimes(1);
    dismiss.mockRestore();
  });

  it('resend unlocks after 60 seconds', async () => {
    await openCodeStep();
    expect(screen.queryByRole('button', { name: 'Send a new code' })).toBeNull();
    expect(screen.getByText(/^New code in \d:\d\d$/)).toBeTruthy();
    await act(() => jest.advanceTimersByTimeAsync(58_000));
    expect(screen.queryByRole('button', { name: 'Send a new code' })).toBeNull();
    await act(() => jest.advanceTimersByTimeAsync(2_000));
    await press('Send a new code');
    expect(fake.signInWithOtp).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/^New code in (1:00|0:59)$/)).toBeTruthy();
  });

  it('counts a new code from its own minute, however late it was asked for', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(300_000));
    await fireEvent.press(screen.getByRole('button', { name: 'Send a new code' }));
    await act(() => jest.advanceTimersByTimeAsync(0));
    expect(screen.getByText(/^New code in (1:00|0:59)$/)).toBeTruthy();
  });

  it('does not wait for a clock that was set back', async () => {
    await openCodeStep();
    jest.setSystemTime(Date.now() - 3_600_000);
    await act(() => jest.advanceTimersByTimeAsync(1_000));
    expect(screen.getByRole('button', { name: 'Send a new code' })).toBeTruthy();
  });

  it('shows a wrong code and starts afresh with the next digit', async () => {
    fake.verifyOtp.mockResolvedValue({ error: new AuthApiError('no', 403, 'otp_expired') });
    await openCodeStep();
    await enterCode('482916');
    expect(screen.getByText('That code didn’t work. Check it, or get a new one.')).toBeTruthy();
    expect(screen.getByLabelText(CODE).props.value).toBe('');
    expect(screen.queryByRole('button', { name: 'Verify' })).toBeNull();
    await enterCode('5');
    expect(screen.queryByText(/didn’t work/)).toBeNull();
    expect(screen.getByLabelText(CODE).props.value).toBe('5');
  });

  it('says a code has expired once its hour is over', async () => {
    fake.verifyOtp.mockResolvedValue({ error: new AuthApiError('no', 403, 'otp_expired') });
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(3_600_000));
    await enterCode('482916');
    expect(screen.getByText('That code has expired. Get a new one.')).toBeTruthy();
  });

  it('keeps the code after a lost connection, so Verify can be pressed again', async () => {
    fake.verifyOtp.mockResolvedValueOnce({ error: new AuthRetryableFetchError('failed', 0) });
    await openCodeStep();
    await enterCode('123456');
    expect(screen.getByText('Offline. Connect to sign in.')).toBeTruthy();
    await press('Verify');
    expect(fake.verifyOtp).toHaveBeenCalledTimes(2);
  });

  it('says so when no new code can be sent, and lets the user try again', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    fake.signInWithOtp.mockResolvedValue({
      error: new AuthApiError('no', 429, 'over_email_send_rate_limit'),
    });
    await press('Send a new code');
    expect(screen.getByText(/^Too many tries for now/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Send a new code' })).toBeTruthy();
  });

  it('says the app is invite only to an address that was not invited', async () => {
    fake.signInWithOtp.mockResolvedValue({ error: new AuthApiError('no', 422, 'otp_disabled') });
    await openCodeStep();
    expect(
      screen.getByText(
        'Spendish is invite only for now. Use the email address you were invited with.',
      ),
    ).toBeTruthy();
    expect(screen.queryByText('Check your email')).toBeNull();
  });

  it('goes back to the email step', async () => {
    await openCodeStep();
    await press('Change email');
    expect(screen.getByLabelText('Email').props.value).toBe(' user@example.com ');
  });

  it('opens again for the same address within the minute, without asking for a code', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(20_000));
    await press('Change email');
    await press('Email me a code');
    expect(fake.signInWithOtp).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Check your email')).toBeTruthy();
    expect(screen.getByText(/^New code in 0:(39|40)$/)).toBeTruthy();
  });

  it('asks for a new code for another address, or once the minute is over', async () => {
    await openCodeStep();
    await press('Change email');
    await fireEvent.changeText(screen.getByLabelText('Email'), 'other@example.com');
    await press('Email me a code');
    expect(fake.signInWithOtp).toHaveBeenLastCalledWith({ email: 'other@example.com' });
    await press('Change email');
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    await press('Email me a code');
    expect(fake.signInWithOtp).toHaveBeenCalledTimes(3);
  });

  it('the back button leads to the email step, not out of the sign-in', async () => {
    const listen = jest.spyOn(BackHandler, 'addEventListener');
    await openCodeStep();
    const onBack = listen.mock.calls.at(-1)?.[1];
    await act(() => {
      expect((onBack as (() => boolean) | undefined)?.()).toBe(true);
    });
    expect(screen.getByText('What’s your email?')).toBeTruthy();
    expect(screen).toHavePathname('/sign-in');
    listen.mockRestore();
  });
});

describe('the pinned action', () => {
  const footer = () => within(screen.getByTestId('screen-footer'));

  it('is the only thing in the footer on both steps, so it does not move between them', async () => {
    await openSignIn();
    expect(footer().getAllByRole('button')).toHaveLength(1);
    expect(footer().getByRole('button', { name: 'Email me a code' })).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@example.com');
    await press('Email me a code');
    expect(footer().getAllByRole('button')).toHaveLength(1);
    expect(footer().getByRole('button', { name: 'Open email app' })).toBeTruthy();
  });
});

describe('the email field', () => {
  it('ticks a whole address', async () => {
    await openSignIn();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@');
    expect(screen.queryByTestId('field-valid')).toBeNull();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@example.com');
    expect(screen.getByTestId('field-valid')).toBeTruthy();
  });

  it('is named by the title above it, and its error is read out with it', async () => {
    fake.signInWithOtp.mockResolvedValue({
      error: new AuthApiError('no', 400, 'email_address_invalid'),
    });
    await openSignIn();
    expect(screen.getByRole('header', { name: 'What’s your email?' })).toBeTruthy();
    expect(screen.getByLabelText('Email').props.accessibilityHint).toBeUndefined();
    await fireEvent.changeText(screen.getByLabelText('Email'), 'user@example.com');
    await press('Email me a code');
    const words = 'That email address doesn’t look right. Check it and try again.';
    expect(screen.getByText(words)).toBeTruthy();
    expect(screen.getByLabelText('Email').props.accessibilityHint).toBe(words);
    // A new address is a new try: the old error no longer describes it.
    await fireEvent.changeText(screen.getByLabelText('Email'), 'other@example.com');
    expect(screen.queryByText(words)).toBeNull();
  });
});

describe('leaving the app at the code step', () => {
  /** The app is killed and opened again: only what is on the phone is left. */
  async function reopen(): Promise<void> {
    await screen.unmount();
    await renderApp();
  }
  const stored = () => [...secureItems.values()].join();

  it('opens on the code step again, with the time that is left', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(20_000));
    await reopen();
    expect(screen).toHavePathname('/sign-in');
    expect(screen.getByText('user@example.com')).toBeTruthy();
    expect(screen.getByText(/^New code in 0:(39|40)$/)).toBeTruthy();
    await enterCode('482916');
    expect(fake.verifyOtp).toHaveBeenCalledWith({
      email: 'user@example.com',
      token: '482916',
      type: 'email',
    });
  });

  it('keeps the consent given before it', async () => {
    await openCodeStep();
    await reopen();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).not.toBeNull();
  });

  it('counts from the newest code', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(60_000));
    await press('Send a new code');
    await reopen();
    expect(screen.getByText(/^New code in 0:5\d$|^New code in 1:00$/)).toBeTruthy();
  });

  it('forgets the address on a change of address, but keeps it in the field', async () => {
    await openCodeStep();
    expect(stored()).toContain('user@example.com');
    await reopen();
    await press('Change email');
    expect(screen.getByLabelText('Email').props.value).toBe('user@example.com');
    expect(stored()).toBe('');
    await reopen();
    expect(screen).toHavePathname('/welcome');
  });

  it('forgets the address on sign-in, and does not show it to whoever signs in next', async () => {
    fake.nameAsked = false; // Only the address may be on the phone here.
    fake.acceptedVersion(NOTICE.version);
    await openCodeStep();
    await act(() => fake.signIn('user-a'));
    await settle();
    expect(stored()).toBe('');
    await act(() => fake.endSession());
    await settle();
    expect(screen.getByLabelText('Email').props.value).toBe('');
  });

  it('forgets the address after the code’s hour, open or closed', async () => {
    await openCodeStep();
    await act(() => jest.advanceTimersByTimeAsync(3_600_000));
    expect(stored()).toBe('');

    await press('Send a new code');
    expect(stored()).not.toBe('');
    await screen.unmount();
    await act(() => jest.advanceTimersByTimeAsync(3_600_000));
    await renderApp();
    expect(screen).toHavePathname('/welcome');
    expect(stored()).toBe('');
  });

  it('goes on without secure storage', async () => {
    const broken = () => Promise.reject(new Error('keystore'));
    const mocks = [
      jest.spyOn(SecureStore, 'getItemAsync').mockImplementation(broken),
      jest.spyOn(SecureStore, 'setItemAsync').mockImplementation(broken),
      jest.spyOn(SecureStore, 'deleteItemAsync').mockImplementation(broken),
    ];
    await openCodeStep();
    expect(screen.getByText('Check your email')).toBeTruthy();
    await press('Change email');
    expect(screen.getByText('What’s your email?')).toBeTruthy();
    mocks.forEach((mock) => mock.mockRestore());
  });

  it('starts as usual when what it kept cannot be read', async () => {
    secureItems.set('sent-code', 'not json');
    await renderApp();
    expect(screen).toHavePathname('/welcome');
    expect(stored()).toBe('');
  });
});

describe('an answer that comes after the user moved on', () => {
  it('a code sent after leaving the screen does not bring them back', async () => {
    let sent = (_: unknown) => undefined as void;
    fake.signInWithOtp.mockReturnValue(new Promise((resolve) => (sent = resolve)));
    await openCodeStep();
    await act(() => router.back());
    expect(screen).toHavePathname('/consent');
    sent({ error: null });
    await settle();
    expect(screen).toHavePathname('/consent');
    expect(secureItems.size).toBe(0);
  });

  it('a refused code says nothing on the email step', async () => {
    const listen = jest.spyOn(BackHandler, 'addEventListener');
    let answer = (_: unknown) => undefined as void;
    fake.verifyOtp.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    await openCodeStep();
    const onBack = listen.mock.calls.at(-1)?.[1];
    await enterCode('482916');
    await act(() => void (onBack as (() => boolean) | undefined)?.());
    answer({ error: new AuthRetryableFetchError('failed', 0) });
    await settle();
    expect(screen.getByText('What’s your email?')).toBeTruthy();
    expect(screen.queryByText('Offline. Connect to sign in.')).toBeNull();
    listen.mockRestore();
  });
});

describe('the way back at the top', () => {
  it('leads from the code to the address, and from there to the step before', async () => {
    await openCodeStep();
    expect(screen.getByLabelText('Step 2 of 3')).toBeTruthy();
    await press('Back');
    expect(screen.getByText('What’s your email?')).toBeTruthy();
    await press('Back');
    expect(screen).toHavePathname('/consent');
    expect(screen.getByLabelText('Step 1 of 3')).toBeTruthy();
    await press('Back');
    expect(screen).toHavePathname('/welcome');
  });
});

describe('a new sign-in', () => {
  it('is confirmed for a moment before the app opens', async () => {
    fake.acceptedVersion(NOTICE.version);
    await openCodeStep();
    await AsyncStorage.removeItem(PENDING_CONSENT_KEY); // Nothing answers it here.
    await act(() => fake.signIn('user-a'));
    await settle();
    expect(screen.getByRole('header', { name: 'You’re in' })).toBeTruthy();
    expect(screen.getByText('Signed in as user@example.com')).toBeTruthy();
    expect(screen).toHavePathname('/sign-in');
    await passGreeting();
    expect(screen).toHavePathname('/');
  });

  it('is confirmed without an address after Google', async () => {
    fake.acceptedVersion(NOTICE.version);
    await openSignIn();
    await AsyncStorage.removeItem(PENDING_CONSENT_KEY); // Nothing answers it here.
    await act(() => fake.signIn('user-a'));
    await settle();
    expect(screen.getByText('Opening Spendish')).toBeTruthy();
  });

  it('is not for a user the app was opened with', async () => {
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
    expect(screen).toHavePathname('/');
  });
});

describe('the session', () => {
  it('signing out ends the session on this phone and leads to the start', async () => {
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
    expect(screen).toHavePathname('/');
    await signOutFromHome();
    expect(fake.signOut).toHaveBeenCalledWith({ scope: 'local' });
    expect(screen).toHavePathname('/welcome');
  });

  it('a session that ends by itself leads to sign-in and says why', async () => {
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
    await act(() => fake.endSession());
    await settle();
    expect(screen).toHavePathname('/sign-in');
    expect(screen.getByText('You’ve been signed out. Sign in again to continue.')).toBeTruthy();
  });

  it('signs out at once, also while the client is still busy with an old token', async () => {
    fake.restoreOldSession('user-a');
    fake.slowStart();
    fake.signOut.mockReturnValue(new Promise(() => undefined));
    await renderApp();
    await act(() => jest.advanceTimersByTimeAsync(2_000));
    await signOutFromHome();
    expect(screen).toHavePathname('/welcome');
    // A refresh that was on its way does not bring the user back.
    await act(() => fake.refreshToken('user-a'));
    await settle();
    expect(screen).toHavePathname('/welcome');
    // Nor does the next start: the session is off the phone.
    await act(() => jest.advanceTimersByTimeAsync(2_000));
    expect(fake.session).toBeNull();
    expect(fake.storedUserId).toBeNull();
  });

  it('a session found revoked at the start leads to sign-in and says why', async () => {
    fake.restoreOldSession('user-a');
    const finish = fake.slowStart();
    await renderApp();
    await act(() => fake.endSession());
    finish();
    await settle();
    expect(screen).toHavePathname('/sign-in');
    expect(screen.getByText('You’ve been signed out. Sign in again to continue.')).toBeTruthy();
  });

  it('opens within two seconds while an old token cannot be refreshed', async () => {
    fake.restoreOldSession('user-a');
    const finish = fake.slowStart();
    await renderApp();
    await act(() => jest.advanceTimersByTimeAsync(1_900));
    expect(screen).toHavePathname('/');
    // Home is open, and its reads wait for the client like any other.
    expect(screen.getByLabelText('Loading your orders')).toBeTruthy();
    // The client gives up without a session: the user it keeps stored is still signed in.
    finish();
    await settle();
    expect(screen).toHavePathname('/');
    // Reads sent without a token are refused. That is a lost connection, not a lost session.
    await act(() => jest.advanceTimersByTimeAsync(3_500));
    expect(screen.getByText('Couldn’t load your orders')).toBeTruthy();
    expect(screen.queryByText(/Sign in again/)).toBeNull();
    // And they are sent again as soon as there is one.
    await act(() => fake.refreshToken('user-a'));
    await settle();
    expect(screen.getByText('Your plate is empty')).toBeTruthy();
  });

  it('stays signed in when the app starts without a connection and the token is old', async () => {
    fake.restoreOldSession('user-a');
    fake.profile = { data: null, error: { message: 'failed' }, status: 0 };
    await renderApp();
    expect(screen).toHavePathname('/');
  });
});
