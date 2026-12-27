import '@/features/auth/testing/appMocks';

import AsyncStorage from '@react-native-async-storage/async-storage';
import { act, screen } from '@testing-library/react-native';
import { router } from 'expo-router';
import { BackHandler } from 'react-native';
import { z } from 'zod';

import { fake } from '@/features/auth/testing/fakeSupabase';
import {
  agree,
  passGreeting,
  press,
  renderApp,
  settle,
  signOutFromHome,
} from '@/features/auth/testing/renderApp';
import { apiFetch } from '@/lib/api';
import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';
import { NOTICE } from '@/lib/notice';

import { PENDING_CONSENT_KEY } from './pendingConsent';

const PENDING = JSON.stringify({ version: NOTICE.version, sha256: NOTICE.sha256 });

type Answer = { status: number; body: unknown } | 'offline';
/** What the API answers next, per path; the last answer repeats. */
const answers: Record<string, Answer[]> = {};
const requests: { path: string; body: unknown; token: string | null }[] = [];

globalThis.fetch = jest.fn((url: string, init: RequestInit) => {
  const path = new URL(url).pathname;
  requests.push({
    path,
    body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined,
    token: new Headers(init.headers).get('Authorization'),
  });
  const queue = answers[path] ?? [];
  const answer = queue.length > 1 ? queue.shift() : queue[0];
  if (answer === undefined || answer === 'offline') {
    return Promise.reject(new TypeError('Network request failed'));
  }
  return Promise.resolve(new Response(JSON.stringify(answer.body), { status: answer.status }));
}) as unknown as typeof fetch;

const accepted = {
  status: 200,
  body: { consent_version: NOTICE.version, consented_at: '2026-12-25T10:00:00Z' },
};
const refused = (status: number, code: string): Answer => ({
  status,
  body: { error: { code, message: 'safe', request_id: 'req-42' } },
});
const posts = () => requests.filter(({ path }) => path === '/v1/consent');

const ok = z.object({ ok: z.literal(true) });
/** A request any screen could make; its outcome is kept, so a refusal is never unhandled. */
function request(path = '/v1/orders/1') {
  const outcome: { value?: unknown; error?: unknown } = {};
  void apiFetch(path, { schema: ok }).then(
    (value) => (outcome.value = value),
    (error: unknown) => (outcome.error = error),
  );
  return outcome;
}

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  requests.length = 0;
  for (const path of Object.keys(answers)) delete answers[path];
  await AsyncStorage.clear();
});

describe('what comes before what', () => {
  /** Whether the words appear on the screen in this order. */
  const inOrder = (...words: string[]) => {
    const drawn = JSON.stringify(screen.toJSON());
    const places = words.map((text) => drawn.indexOf(`"${text}"`));
    return places.every((place, index) => place > (places[index - 1] ?? -1));
  };

  it('puts the notice before the tick that says it was read, and the ticks last', async () => {
    await renderApp();
    await press('Get started');
    expect(
      inOrder(
        'Your data, your call',
        'We take',
        'We leave out',
        'The PDF itself is deleted after 30 days. Export or delete everything any time.',
        'Read the full privacy notice',
        'I am 18 or older',
        'I have read the notice and I agree',
        'Agree and continue',
      ),
    ).toBe(true);
  });

  it('labels the sample numbers of the welcome where they are', async () => {
    await renderApp();
    expect(inOrder('Sample numbers', 'in 6 months', 'orders', 'in fees')).toBe(true);
    expect(screen.getByLabelText('Spendish')).toBeTruthy();
  });
});

describe('sending the consent after sign-in', () => {
  it('posts the pending consent once after sign-in, then clears it', async () => {
    answers['/v1/consent'] = [accepted];
    await renderApp();
    await press('Get started');
    await agree();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBe(PENDING);
    expect(screen).toHavePathname('/sign-in');
    expect(posts()).toHaveLength(0);

    await act(() => fake.signIn('user-a'));
    await settle();
    await passGreeting();

    expect(posts()).toEqual([
      {
        path: '/v1/consent',
        body: {
          notice_version: NOTICE.version,
          notice_sha256: NOTICE.sha256,
          age_confirmed: true,
        },
        token: 'Bearer token-user-a',
      },
    ]);
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();
    expect(screen).toHavePathname('/');
  });

  it('sends a consent left over from a killed app on the next start', async () => {
    answers['/v1/consent'] = [accepted];
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
    fake.restoreSession('user-a');
    await renderApp();
    expect(posts()).toHaveLength(1);
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();
    expect(screen).toHavePathname('/');
  });

  it('keeps the consent when the post fails, says so and sends it on retry', async () => {
    answers['/v1/consent'] = [refused(500, 'internal_error'), 'offline', accepted];
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByText('Couldn’t save your consent')).toBeTruthy();
    expect(screen.getByText(/req-42/)).toBeTruthy();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBe(PENDING);

    await press('Try again');
    expect(screen.getByText(/Check your connection/)).toBeTruthy();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBe(PENDING);

    await press('Try again');
    expect(posts()).toHaveLength(3);
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();
    expect(screen).toHavePathname('/');
  });

  it('does not hold the splash for the post: it says that the consent is being saved', async () => {
    answers['/v1/consent'] = [accepted];
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
    fake.restoreSession('user-a');
    const finish = fake.slowStart();
    await renderApp();
    expect(screen.getByText('Saving your consent')).toBeTruthy();
    finish();
    await settle();
    expect(posts()).toHaveLength(1);
    expect(screen).toHavePathname('/');
  });

  it('can be left while the consent is saved, and what the next user accepts stays', async () => {
    let answerFirst = (_: Response) => undefined as void;
    jest
      .mocked(fetch)
      .mockImplementationOnce(() => new Promise((resolve) => (answerFirst = resolve)));
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByText('Saving your consent')).toBeTruthy();
    await press('Sign out');
    expect(screen).toHavePathname('/welcome');
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBeNull();

    await press('Get started');
    await agree();
    answerFirst(new Response(JSON.stringify(accepted.body), { status: 200 }));
    await settle();
    expect(await AsyncStorage.getItem(PENDING_CONSENT_KEY)).toBe(PENDING);
  });

  it('shows update-required when the API serves a newer notice (422), and asks no more', async () => {
    answers['/v1/consent'] = [refused(422, 'validation_error')];
    await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByText('Time to update')).toBeTruthy();
    await settle();
    expect(posts()).toHaveLength(1);
  });

  it('ignores a stored consent to another notice and asks for this one', async () => {
    await AsyncStorage.setItem(
      PENDING_CONSENT_KEY,
      JSON.stringify({ version: 'v0', sha256: 'a'.repeat(64) }),
    );
    fake.restoreSession('user-a');
    fake.acceptedVersion('v0');
    await renderApp();
    expect(posts()).toHaveLength(0);
    expect(screen.getByText('We updated our privacy notice')).toBeTruthy();
  });
});

describe('the consent on file', () => {
  it('opens the app when the profile holds this notice version', async () => {
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
    expect(screen).toHavePathname('/');
    expect(posts()).toHaveLength(0);
  });

  it('asks a signed-in user without a consent, posts it and opens the app', async () => {
    answers['/v1/consent'] = [accepted];
    fake.restoreSession('user-a');
    await renderApp();
    expect(screen.getByText('Your data, your call')).toBeTruthy();
    await agree();
    expect(posts()).toHaveLength(1);
    expect(screen).toHavePathname('/');
  });

  it('reads the profile again after one failed read, so an old consent is still found', async () => {
    fake.restoreSession('user-a');
    fake.acceptedVersion('v0');
    fake.profileFailures = 1;
    await renderApp();
    expect(fake.profileReads).toBe(2);
    expect(screen.getByText('We updated our privacy notice')).toBeTruthy();
  });

  it('opens Home at once for a user the phone knows, and still asks when the answer is late', async () => {
    answers['/v1/consent'] = [accepted];
    fake.restoreSession('user-a');
    const finish = fake.slowStart();
    await renderApp();
    expect(screen).toHavePathname('/');
    await act(() => jest.advanceTimersByTimeAsync(2_000));
    expect(screen).toHavePathname('/');

    finish();
    await settle();
    expect(screen).toHavePathname('/review-consent');
    expect(screen.getByText('Your data, your call')).toBeTruthy();
    await agree();
    expect(posts()).toHaveLength(1);
    expect(screen).toHavePathname('/');
  });

  it('asks after a new sign-in too when the answer comes after the wait', async () => {
    await renderApp();
    fake.acceptedVersion('v0');
    const finish = fake.slowStart();
    await act(() => fake.signIn('user-a'));
    await settle();
    expect(screen).toHavePathname('/welcome');
    await passGreeting();
    expect(screen).toHavePathname('/');
    finish();
    await settle();
    expect(screen.getByText('We updated our privacy notice')).toBeTruthy();
  });

  it('opens the app when the profile cannot be read: the API still guards every write', async () => {
    fake.restoreSession('user-a');
    fake.profile = { data: null, error: { message: 'failed' }, status: 0 };
    await renderApp();
    expect(screen).toHavePathname('/');
  });
});

it('checks the consent afresh when the same user signs in again', async () => {
  answers['/v1/consent'] = ['offline'];
  await AsyncStorage.setItem(PENDING_CONSENT_KEY, PENDING);
  fake.restoreSession('user-a');
  await renderApp();
  expect(screen.getByText('Couldn’t save your consent')).toBeTruthy();
  await press('Sign out');
  fake.acceptedVersion(NOTICE.version);
  const finish = fake.slowStart();
  await act(() => fake.signIn('user-a'));
  await settle();
  // Not the old failure: the new check is still running.
  expect(screen.queryByText('Couldn’t save your consent')).toBeNull();
  finish();
  await passGreeting();
  expect(screen).toHavePathname('/');
});

describe('consent asked for by the API', () => {
  async function openApp() {
    fake.restoreSession('user-a');
    fake.acceptedVersion(NOTICE.version);
    await renderApp();
  }

  it('a 403 consent_required from any request routes to consent and retries the request after', async () => {
    answers['/v1/consent'] = [accepted];
    answers['/v1/orders/1'] = [
      refused(403, 'consent_required'),
      { status: 200, body: { ok: true } },
    ];
    await openApp();
    const outcome = request();
    await settle();
    expect(screen).toHavePathname('/review-consent');
    expect(outcome).toEqual({});

    await agree();
    expect(outcome).toEqual({ value: { ok: true } });
    expect(requests.filter(({ path }) => path === '/v1/orders/1')).toHaveLength(2);
    expect(screen).toHavePathname('/');
  });

  it('keeps the open screens when the consent only goes through on "Try again"', async () => {
    answers['/v1/consent'] = ['offline', accepted];
    answers['/v1/orders/1'] = [
      refused(403, 'consent_required'),
      { status: 200, body: { ok: true } },
    ];
    await openApp();
    await act(() => router.push('/settings'));
    expect(router.canGoBack()).toBe(true);
    const outcome = request();
    await settle();
    await agree();
    expect(screen.getByText('Couldn’t save your consent')).toBeTruthy();
    await press('Try again');
    expect(outcome).toEqual({ value: { ok: true } });
    expect(screen).toHavePathname('/settings');
    // The screen that was pushed is still on top of the first one.
    expect(router.canGoBack()).toBe(true);
  });

  it('the back button leaves the app instead of going around the consent', async () => {
    const listen = jest.spyOn(BackHandler, 'addEventListener');
    const exit = jest.spyOn(BackHandler, 'exitApp').mockReturnValue(undefined);
    answers['/v1/orders/1'] = [refused(403, 'consent_required')];
    await openApp();
    request();
    await settle();
    const onBack = listen.mock.calls.at(-1)?.[1] as (() => boolean) | undefined;
    expect(onBack?.()).toBe(true);
    expect(exit).toHaveBeenCalledTimes(1);
    expect(screen).toHavePathname('/review-consent');
    listen.mockRestore();
    exit.mockRestore();
  });

  it('opens one consent screen for requests that fail together, and one post answers all', async () => {
    answers['/v1/consent'] = [accepted];
    answers['/v1/a'] = [refused(403, 'consent_required'), { status: 200, body: { ok: true } }];
    answers['/v1/b'] = [refused(403, 'consent_required'), { status: 200, body: { ok: true } }];
    await openApp();
    const outcomes = [request('/v1/a'), request('/v1/b')];
    await settle();
    await agree();
    expect(posts()).toHaveLength(1);
    expect(outcomes).toEqual([{ value: { ok: true } }, { value: { ok: true } }]);
    // One screen was opened: going back from Home leads nowhere.
    expect(screen).toHavePathname('/');
    expect(router.canGoBack()).toBe(false);
  });

  it('posts once when Agree is pressed twice', async () => {
    answers['/v1/consent'] = [accepted];
    fake.restoreSession('user-a');
    await renderApp();
    await press('I am 18 or older', 'checkbox');
    await press('I have read the notice and I agree', 'checkbox');
    const button = screen.getByRole('button', { name: 'Agree and continue' });
    await act(() => {
      button.props.onClick();
      button.props.onClick();
    });
    await settle();
    expect(posts()).toHaveLength(1);
  });

  it('gives up on waiting requests when the user signs out instead', async () => {
    answers['/v1/orders/1'] = [refused(403, 'consent_required')];
    await openApp();
    const outcome = request();
    await settle();
    await press('Sign out');
    expect(outcome.error).toBeInstanceOf(ApiError);
    expect(requests.filter(({ path }) => path === '/v1/orders/1')).toHaveLength(1);
    expect(screen).toHavePathname('/welcome');
  });

  it('a late 403 of a user who left opens nothing and is never sent again as the next user', async () => {
    await openApp();
    await signOutFromHome();
    answers['/v1/orders/1'] = [refused(403, 'consent_required')];
    const outcome = request();
    await settle();
    expect(screen).toHavePathname('/welcome');
    await act(() => router.navigate('/'));
    expect(screen).toHavePathname('/welcome');

    await act(() => fake.signIn('user-b'));
    await passGreeting();
    expect(outcome.error).toBeInstanceOf(ApiError);
    expect(requests.filter(({ path }) => path === '/v1/orders/1')).toHaveLength(1);
    expect(screen).toHavePathname('/');
  });

  it.each([
    [403, 'consent_required'],
    [426, 'app_update_required'],
  ])('a %i while the sign-out is still under way opens nothing', async (status, code) => {
    let finish = (_: unknown) => undefined as void;
    fake.signOut.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    await openApp();
    let answer = (_: Response) => undefined as void;
    jest.mocked(fetch).mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)));
    const outcome = request();
    await signOutFromHome();
    // The client still holds the session.
    expect(fake.session).not.toBeNull();
    const body = { error: { code, message: 'safe', request_id: 'req-42' } };
    answer(new Response(JSON.stringify(body), { status }));
    await settle();
    expect(outcome.error).toMatchObject({ code });
    expect(appGate.read()).toEqual({ consentRequired: false, updateRequired: false });
    expect(screen).toHavePathname('/welcome');
    finish({ error: null });
    await settle();
  });

  it('a 426 app_update_required from any request shows update-required', async () => {
    answers['/v1/orders/1'] = [refused(426, 'app_update_required')];
    await openApp();
    const outcome = request();
    await settle();
    expect(screen).toHavePathname('/update-required');
    expect(outcome.error).toMatchObject({ code: 'app_update_required' });
  });
});
