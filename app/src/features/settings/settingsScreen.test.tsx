/** Settings and the guide, on the app's real routes. */
import '@/features/auth/testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { GoogleSignin } from '@react-native-google-signin/google-signin';
import { AuthRetryableFetchError } from '@supabase/supabase-js';
import { onlineManager, QueryClient } from '@tanstack/react-query';
import { act, fireEvent, screen } from '@testing-library/react-native';
import { router } from 'expo-router';
import { BackHandler, DeviceEventEmitter } from 'react-native';
import { z } from 'zod';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp, settle } from '@/features/auth/testing/renderApp';
import { PENDING_CONSENT_KEY } from '@/features/consent/pendingConsent';
import { apiFetch } from '@/lib/api';
import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';
import { NOTICE } from '@/lib/notice';
import { UNSAVED_KEY } from '@/lib/shareIntake';
import { disk } from '@/lib/testing/fakeFiles';
import { enqueue, readQueue } from '@/lib/uploadQueue';

import { cancelExport, exportMyData, forgetExport } from './dataExport';

jest.mock('@/lib/config', () => {
  const { config } = jest.requireActual<typeof import('@/lib/config')>('@/lib/config');
  return { config: { ...config, googleWebClientId: 'web-client.apps.googleusercontent.com' } };
});
jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);
// A closed sheet is gone at once.
jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
// Native too: the test runtime's Web Crypto stands in for it.
jest.mock('expo-crypto', () => ({ randomUUID: () => crypto.randomUUID() }));
jest.mock('./dataExport', () => ({
  exportMyData: jest.fn(),
  cancelExport: jest.fn(),
  forgetExport: jest.fn(),
  keepExportsClear: () => () => undefined,
}));

const google = jest.mocked(GoogleSignin);
const exportData = jest.mocked(exportMyData);
const DELETED = { status: 204 };
const REAUTH = { status: 403, code: 'reauth_required' };

/** What the API answers to each `DELETE /v1/me`, in turn. */
type Answer = { status: number; code?: string } | 'lost' | Promise<Response>;
let answers: Answer[] = [];
const deletes = jest.fn();
globalThis.fetch = jest.fn((url: string, init: RequestInit) => {
  // An upload stays on its way until it is stopped.
  if (url.endsWith('/v1/invoices')) {
    return new Promise((_, reject) =>
      init.signal?.addEventListener('abort', () => reject(new Error('stopped'))),
    );
  }
  // The app wakes the server as it opens.
  if (url.endsWith('/v1/health')) return Promise.resolve(new Response('{}', { status: 200 }));
  deletes(`${init.method ?? 'GET'} ${new URL(url).pathname}`);
  const answer = answers.shift();
  if (answer === undefined || answer === 'lost') {
    return Promise.reject(new TypeError('Network request failed'));
  }
  if (answer instanceof Promise) return answer;
  const { status, code } = answer;
  const body = code && JSON.stringify({ error: { code, message: 'safe', request_id: 'req-9' } });
  return Promise.resolve(new Response(body ?? null, { status }));
}) as unknown as typeof fetch;

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const header = (name: string) => screen.getByRole('header', { name });
const row = async (name: RegExp) => {
  await fireEvent.press(button(name));
  await settle();
};

async function openSettings(): Promise<void> {
  await renderApp('/settings');
}
async function openDelete(): Promise<void> {
  await openSettings();
  await row(/^Delete account/);
}
/** The code from the email signs the same user in again. */
async function signInAgainByCode(): Promise<void> {
  fake.verifyOtp.mockImplementation(() => {
    fake.signIn('user-a');
    return Promise.resolve({ error: null });
  });
  await press('Email me a code instead');
  await fireEvent.changeText(screen.getByLabelText('6-digit code'), '123456');
  await settle();
}

/** An invoice on its way to the API, and one that was shared and found no room on the phone. */
async function leaveFiles(): Promise<void> {
  await act(async () => {
    await enqueue([{ uri: disk.put('file://picked/a.pdf', '%PDF-1.7'), name: 'a.pdf' }]);
  });
  await AsyncStorage.setItem(UNSAVED_KEY, JSON.stringify([{ hash: 'abc', userId: 'user-a' }]));
  expect(await filesLeft()).toEqual({ queued: 1, copies: 1, unsaved: true });
}
const filesLeft = async () => ({
  queued: readQueue().items.length,
  copies: disk.under('file://document/').filter((uri) => uri.endsWith('.pdf')).length,
  unsaved: (await AsyncStorage.getItem(UNSAVED_KEY)) !== null,
});
const NO_FILES = { queued: 0, copies: 0, unsaved: false };

beforeEach(async () => {
  fake.reset();
  disk.reset();
  appGate.reset();
  await AsyncStorage.clear();
  answers = [];
  deletes.mockClear();
  google.signIn.mockReset();
  google.signOut.mockClear();
  exportData.mockReset().mockResolvedValue(undefined);
  jest.mocked(cancelExport).mockClear();
  jest.mocked(forgetExport).mockClear();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
  fake.counts = { orders: 62, invoices: 64, pdfs: 9 };
});
afterEach(async () => {
  await act(async () => onlineManager.setOnline(true));
});

describe('the update screen', () => {
  async function openTooOld(): Promise<void> {
    await renderApp();
    await act(async () => appGate.requireUpdate());
    await settle();
    expect(screen).toHavePathname('/update-required');
  }

  it('still deletes the account, after a fresh sign-in', async () => {
    answers = [REAUTH, DELETED];
    await openTooOld();
    await press('Delete account');
    // The API gives this version no export.
    expect(screen.queryByText('Export my data first')).toBeNull();
    await press('Delete everything');
    await signInAgainByCode();
    expect(deletes.mock.calls).toEqual([['DELETE /v1/me'], ['DELETE /v1/me']]);
    expect(screen).toHavePathname('/update-required');
    expect(screen.getByText(/^Your account is deleted\./)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Delete account' })).toBeNull();
    expect(fake.session).toBeNull();
  });

  it('still signs out, and then offers neither again', async () => {
    await openTooOld();
    await press('Sign out');
    expect(fake.session).toBeNull();
    expect(screen.getByRole('header', { name: 'Time to update' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Delete account' })).toBeNull();
  });

  it('keeps the privacy notice open', async () => {
    await openTooOld();
    await press('Read the privacy notice', 'link');
    expect(screen).toHavePathname('/notice');
    await press('Back');
    expect(screen).toHavePathname('/update-required');
  });
});

describe('Settings', () => {
  it('is opened from Account, and shows the account, what it holds and the versions', async () => {
    fake.provider = 'google';
    await renderApp();
    await press('Account', 'tab');
    await press('Settings');
    expect(screen).toHavePathname('/settings');
    expect(screen.getByText('user-a@example.com\nSigned in with Google')).toBeTruthy();
    ['62', '64', '9'].forEach((count) => expect(screen.getByText(count)).toBeTruthy());
    expect(screen.getByText(new RegExp(`Privacy notice ${NOTICE.version}$`))).toBeTruthy();
    await press('Back');
    expect(screen).toHavePathname('/account');
  });

  it('leads to the privacy notice', async () => {
    await openSettings();
    await press('Privacy notice');
    expect(screen).toHavePathname('/notice');
  });

  it('shows no zero for numbers it could not read, and reads them again', async () => {
    fake.counts = 'offline';
    await openSettings();
    await act(() => jest.advanceTimersByTimeAsync(5_000));
    expect(screen.getByText('Couldn’t load your counts.')).toBeTruthy();
    expect(screen.getAllByText('–')).toHaveLength(3);
    fake.counts = { orders: 1, invoices: 2, pdfs: 0 };
    await press('Try again');
    expect(screen.getByText('0')).toBeTruthy();
    expect(screen.queryByText('–')).toBeNull();
  });

  it('offline: says so, blocks what needs internet, and still signs out', async () => {
    await openSettings();
    await act(async () => onlineManager.setOnline(false));
    expect(screen.getByText('Offline. Some settings need internet.')).toBeTruthy();
    for (const name of [/^Export my data.*Needs internet/, /^Delete account.*Needs internet/]) {
      expect(button(name).props.accessibilityState.disabled).toBe(true);
    }
    await press('Sign out');
    expect(screen).toHavePathname('/welcome');
  });
});

describe('Export my data', () => {
  it('says that it is being prepared, and goes away when the share menu closes', async () => {
    let done = () => undefined as void;
    exportData.mockReturnValue(new Promise<void>((resolve) => (done = resolve)));
    await openSettings();
    await row(/^Export my data/);
    expect(header('Preparing your export')).toBeTruthy();
    done();
    await act(() => jest.advanceTimersByTimeAsync(1_000));
    expect(screen.queryByText('Preparing your export')).toBeNull();
    expect(exportData).toHaveBeenCalledTimes(1);
  });

  it('can be cancelled, and an old try says nothing about the next', async () => {
    let failFirst = (_: Error) => undefined as void;
    exportData.mockReturnValueOnce(new Promise<void>((_, reject) => (failFirst = reject)));
    await openSettings();
    await row(/^Export my data/);
    await press('Cancel');
    expect(cancelExport).toHaveBeenCalledTimes(1);
    exportData.mockReturnValue(new Promise<void>(() => undefined));
    await act(() => jest.advanceTimersByTimeAsync(1_000));
    await row(/^Export my data/);
    failFirst(new ApiError('network', 0));
    await settle();
    expect(header('Preparing your export')).toBeTruthy();
  });

  it.each([
    [new ApiError('internal_error', 500, { requestId: 'req-5' }), /request ID req-5/],
    [new ApiError('rate_limited', 429, { retryAfterSeconds: 60 }), /Too many requests/],
    [new ApiError('network', 0), /Check your connection/],
    [new ApiError('storage_full', 0), /out of space/],
    [new Error('content://secret/path'), /^Something went wrong/],
  ])('explains %p, and tries again', async (error, words) => {
    exportData.mockRejectedValueOnce(error);
    await openSettings();
    await row(/^Export my data/);
    expect(header('Couldn’t prepare your export')).toBeTruthy();
    expect(screen.getByText('Nothing was shared.')).toBeTruthy();
    expect(screen.getByText(words)).toBeTruthy();
    expect(screen.queryByText(/secret/)).toBeNull();
    await press('Try again');
    expect(exportData).toHaveBeenCalledTimes(2);
  });
});

describe('Delete account', () => {
  it('needs no consent: also from the screen that asks for one', async () => {
    fake.acceptedVersion('v0');
    answers = [REAUTH, DELETED];
    await renderApp();
    expect(screen).toHavePathname('/review-consent');
    await press('Delete account');
    expect(header('Delete your account?')).toBeTruthy();
    // The API gives no export while a consent is outstanding.
    expect(screen.queryByRole('button', { name: 'Export my data first' })).toBeNull();
    await press('Delete everything');
    await signInAgainByCode();
    expect(deletes.mock.calls).toEqual([['DELETE /v1/me'], ['DELETE /v1/me']]);
    expect(screen).toHavePathname('/welcome');
    expect(screen.getByText('Your account is deleted.')).toBeTruthy();
  });

  it('goes through while other requests wait for a consent the API asked for', async () => {
    answers = [{ status: 403, code: 'consent_required' }, DELETED];
    await renderApp();
    const waiting = apiFetch('/v1/orders/1', { schema: z.unknown() }).catch(() => 'dropped');
    await settle();
    expect(screen).toHavePathname('/review-consent');
    // The screen has just opened; it reads the account first.
    await settle();
    await press('Delete account');
    await press('Delete everything');
    expect(deletes.mock.calls).toEqual([['GET /v1/orders/1'], ['DELETE /v1/me']]);
    expect(screen).toHavePathname('/welcome');
    await expect(waiting).resolves.toBe('dropped');
  });

  it('first says what goes and what stays, and deletes nothing yet', async () => {
    await openDelete();
    expect(header('Delete your account?')).toBeTruthy();
    expect(
      screen.getByText(
        '62 orders, 64 invoices, 9 PDFs, your corrections and your sign-in go for good. This can’t be undone.',
      ),
    ).toBeTruthy();
    expect(screen.getByText(/we keep proof that you agreed/)).toBeTruthy();
    await press('Read the privacy notice', 'link');
    expect(screen).toHavePathname('/notice');
    await act(() => router.back());
    await press('Keep my account');
    expect(deletes).not.toHaveBeenCalled();
  });

  it('shows the way out whole or not at all: not over the keyboard', async () => {
    answers = [REAUTH];
    await openDelete();
    await press('Delete everything');
    await press('Email me a code instead');
    const keyboard = (event: 'keyboardDidShow' | 'keyboardDidHide') =>
      act(async () => DeviceEventEmitter.emit(event, { endCoordinates: { height: 300 } }));
    await keyboard('keyboardDidShow');
    expect(header('Check your email')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Keep my account' })).toBeNull();
    // The scrim behind the sheet.
    expect(button('Close')).toBeTruthy();
    await keyboard('keyboardDidHide');
    await press('Keep my account');
    expect(screen.queryByText('Check your email')).toBeNull();
    expect(deletes).toHaveBeenCalledTimes(1);
  });

  it('Back cancels while the keyboard hides the button', async () => {
    const listen = jest.spyOn(BackHandler, 'addEventListener');
    answers = [REAUTH];
    await openDelete();
    await press('Delete everything');
    await press('Email me a code instead');
    await act(async () =>
      DeviceEventEmitter.emit('keyboardDidShow', { endCoordinates: { height: 300 } }),
    );
    expect(screen.queryByRole('button', { name: 'Keep my account' })).toBeNull();
    // Android asks the newest listener first.
    const onBack = listen.mock.calls.at(-1)?.[1] as (() => boolean) | undefined;
    await act(async () => expect(onBack?.()).toBe(true));
    await settle();
    expect(screen.queryByText('Check your email')).toBeNull();
    expect(screen).toHavePathname('/settings');
    expect(deletes).toHaveBeenCalledTimes(1);
    listen.mockRestore();
  });

  it('offers the export first', async () => {
    await openDelete();
    await press('Export my data first');
    expect(exportData).toHaveBeenCalledTimes(1);
    expect(deletes).not.toHaveBeenCalled();
  });

  it('account delete on reauth_required asks for a fresh sign-in, then retries DELETE /v1/me once', async () => {
    answers = [REAUTH, DELETED];
    await openDelete();
    await press('Delete everything');
    expect(header('Confirm it’s you')).toBeTruthy();
    await signInAgainByCode();
    expect(fake.signInWithOtp).toHaveBeenCalledWith({
      email: 'user-a@example.com',
      options: { shouldCreateUser: false },
    });
    expect(deletes.mock.calls).toEqual([['DELETE /v1/me'], ['DELETE /v1/me']]);
    expect(screen).toHavePathname('/welcome');
  });

  it('does not ask for a sign-in again and again', async () => {
    answers = [REAUTH, REAUTH];
    await openDelete();
    await press('Delete everything');
    await signInAgainByCode();
    expect(header('We couldn’t finish deleting your account')).toBeTruthy();
    expect(deletes).toHaveBeenCalledTimes(2);
  });

  it('takes Google too, but only with the same account', async () => {
    const chosen = (email: string) =>
      google.signIn.mockResolvedValueOnce({
        type: 'success',
        data: { idToken: 'token', user: { email } } as never,
      });
    answers = [REAUTH, DELETED];
    await openDelete();
    await press('Delete everything');
    chosen('someone-else@example.com');
    await press('Continue with Google');
    expect(screen.getByText(/^That’s a different account/)).toBeTruthy();
    google.signIn.mockResolvedValueOnce({ type: 'cancelled', data: null });
    await press('Continue with Google');
    expect(deletes).toHaveBeenCalledTimes(1);

    chosen('user-a@example.com');
    await press('Continue with Google');
    expect(deletes).toHaveBeenCalledTimes(2);
    expect(screen).toHavePathname('/welcome');
  });

  it('deletes nothing for a sign-in that ends after the user changed their mind', async () => {
    let finish = (_: unknown) => undefined as void;
    fake.signInWithIdToken.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    google.signIn.mockResolvedValueOnce({
      type: 'success',
      data: { idToken: 'token', user: { email: 'user-a@example.com' } } as never,
    });
    answers = [REAUTH, DELETED];
    await openDelete();
    await press('Delete everything');
    await press('Continue with Google');
    await press('Keep my account');
    finish({ error: null });
    await settle();
    expect(deletes).toHaveBeenCalledTimes(1);
  });

  it('after account delete the session, the queue, the pending consent and the caches are wiped and the app shows Welcome', async () => {
    const cleared = jest.spyOn(QueryClient.prototype, 'clear');
    answers = [DELETED];
    await openDelete();
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, '{}');
    await leaveFiles();
    await press('Delete everything');
    expect(screen).toHavePathname('/welcome');
    expect(fake.session).toBeNull();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();
    expect(await filesLeft()).toEqual(NO_FILES);
    expect(cleared).toHaveBeenCalled();
    cleared.mockRestore();
    expect(forgetExport).toHaveBeenCalled();
    expect(google.signOut).toHaveBeenCalled();
    // Not "you've been signed out": the user did this.
    expect(screen.queryByText(/signed out/)).toBeNull();
    expect(screen.getByText('Your account is deleted.')).toBeTruthy();
  });

  it('a lost answer is not a failure: it says that it does not know, and asks again', async () => {
    answers = ['lost', DELETED];
    await openDelete();
    await press('Delete everything');
    expect(header('We don’t know yet if it’s deleted')).toBeTruthy();
    expect(screen.queryByText(/couldn’t finish/)).toBeNull();
    await press('Try again');
    expect(screen).toHavePathname('/welcome');
  });

  it('leaves no file behind when the answer is lost and the session then ends by itself', async () => {
    answers = ['lost'];
    await openDelete();
    await leaveFiles();
    await press('Delete everything');
    expect((await filesLeft()).queued).toBe(1);
    await act(async () => fake.endSession());
    await settle();
    expect(await filesLeft()).toEqual(NO_FILES);
  });

  it('a lost answer, then a sign-in too old and the account gone: deleted, without a sign-in', async () => {
    answers = ['lost', REAUTH];
    await openDelete();
    await press('Delete everything');
    fake.accountGone();
    await press('Try again');
    expect(screen).toHavePathname('/welcome');
    expect(screen.getByText('Your account is deleted.')).toBeTruthy();
    expect(fake.signInWithOtp).not.toHaveBeenCalled();
    expect(google.signIn).not.toHaveBeenCalled();
    expect(fake.session).toBeNull();
  });

  it('does not know either when nobody can say whether the account is still there', async () => {
    answers = ['lost', REAUTH];
    await openDelete();
    await press('Delete everything');
    fake.getUser.mockResolvedValue({
      data: { user: null },
      error: new AuthRetryableFetchError('failed', 0),
    });
    await press('Try again');
    expect(header('We don’t know yet if it’s deleted')).toBeTruthy();
    expect(screen.queryByText('Confirm it’s you')).toBeNull();
  });

  it('never makes an account with Google when it is gone by the time one is chosen', async () => {
    answers = [REAUTH];
    await openDelete();
    await press('Delete everything');
    fake.accountGone();
    google.signIn.mockResolvedValueOnce({
      type: 'success',
      data: { idToken: 'token', user: { email: 'user-a@example.com' } } as never,
    });
    await press('Continue with Google');
    expect(fake.signInWithIdToken).not.toHaveBeenCalled();
    expect(screen.getByText('Your account is deleted.')).toBeTruthy();
  });

  it('a refused session is a failure, not an unknown end', async () => {
    // Refused, renewed, refused again, while the phone still holds the session.
    answers = [
      { status: 401, code: 'unauthorized' },
      { status: 401, code: 'unauthorized' },
    ];
    await openDelete();
    await press('Delete everything');
    expect(header('We couldn’t finish deleting your account')).toBeTruthy();
    expect(screen.queryByText(/We don’t know yet/)).toBeNull();
  });

  it('"Try again" waits for a connection', async () => {
    answers = ['lost'];
    await openDelete();
    await press('Delete everything');
    await act(async () => onlineManager.setOnline(false));
    expect(button('Connect to try again').props.accessibilityState.disabled).toBe(true);
    await act(async () => onlineManager.setOnline(true));
    expect(button('Try again').props.accessibilityState.disabled).toBe(false);
  });

  it('opens on the code step again when the app was closed to read the email', async () => {
    answers = [REAUTH, REAUTH, DELETED];
    await openDelete();
    await press('Delete everything');
    await press('Email me a code instead');
    expect(header('Check your email')).toBeTruthy();
    await screen.unmount();

    await openDelete();
    await press('Delete everything');
    expect(header('Check your email')).toBeTruthy();
    expect(fake.signInWithOtp).toHaveBeenCalledTimes(1);
    await fireEvent.changeText(screen.getByLabelText('6-digit code'), '123456');
    await settle();
    expect(deletes).toHaveBeenCalledTimes(3);
    expect(screen.getByText('Your account is deleted.')).toBeTruthy();
  });

  it.each([
    ['the code', fake.verifyOtp],
    ['Google', fake.signInWithIdToken],
  ])('signing in again with %s cannot undo a later "Sign out"', async (way, request) => {
    let answer = () => undefined as void;
    request.mockImplementation(
      () =>
        new Promise((resolve) => {
          answer = () => {
            fake.signIn('user-a');
            resolve({ error: null });
          };
        }),
    );
    answers = [REAUTH];
    await openDelete();
    await press('Delete everything');
    if (way === 'Google') {
      google.signIn.mockResolvedValueOnce({
        type: 'success',
        data: { idToken: 'token', user: { email: 'user-a@example.com' } } as never,
      });
      await press('Continue with Google');
    } else {
      await press('Email me a code instead');
      await fireEvent.changeText(screen.getByLabelText('6-digit code'), '123456');
      await settle();
    }
    expect(request).toHaveBeenCalledTimes(1);
    await press('Keep my account');
    await press('Sign out');
    expect(screen).toHavePathname('/welcome');

    await act(async () => answer());
    await settle();
    expect(screen).toHavePathname('/welcome');
    expect(fake.session).toBeNull();
    expect(fake.signOut).toHaveBeenCalledTimes(2);
    expect(deletes).toHaveBeenCalledTimes(1);
  });

  it('a failure gives the request ID and does not claim that anything is gone', async () => {
    answers = [{ status: 500, code: 'internal_error' }];
    await openDelete();
    await press('Delete everything');
    expect(header('We couldn’t finish deleting your account')).toBeTruthy();
    expect(screen.getByText(/request ID req-9/)).toBeTruthy();
    await press('Not now');
    expect(screen).toHavePathname('/settings');
  });

  it('is sent once for a double tap, and cannot be closed while it runs', async () => {
    answers = [new Promise<Response>(() => undefined)];
    await openDelete();
    const { onClick } = button('Delete everything').props;
    await act(() => {
      onClick();
      onClick();
    });
    await settle();
    expect(deletes).toHaveBeenCalledTimes(1);
    await press('Close'); // The scrim.
    expect(header('Deleting your account…')).toBeTruthy();
  });

  it('asks for a connection when it drops, and queues nothing', async () => {
    await openDelete();
    await act(async () => onlineManager.setOnline(false));
    expect(screen.getByText('Offline. Deleting needs internet.')).toBeTruthy();
    expect(button('Connect to delete your account').props.accessibilityState.disabled).toBe(true);
    await act(async () => onlineManager.setOnline(true));
    await settle();
    expect(deletes).not.toHaveBeenCalled();
  });
});

describe('the guide', () => {
  it('explains the three steps, plays one when it is tapped, and leads to the upload', async () => {
    await openSettings();
    await press('How to get invoices');
    expect(screen).toHavePathname('/guide');
    const second = /^Step 2\. Open an order and tap “Invoice”, next to the download icon/;
    expect(button(second).props.accessibilityState.selected).toBe(false);
    await row(second);
    expect(button(second).props.accessibilityState.selected).toBe(true);
    await press('Choose invoices');
    expect(screen).toHavePathname('/upload');
  });
});
