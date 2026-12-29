import { AuthApiError, AuthRetryableFetchError } from '@supabase/supabase-js';
import { createDownloadResumable } from 'expo-file-system/legacy';
import { shareAsync } from 'expo-sharing';
import { AppState } from 'react-native';

import { ApiError } from '@/lib/errors';
import { cancelSharing, forgetSharedFiles, keepSharedFilesClear } from '@/lib/sharedFile';
import { mockAppState } from '@/lib/testing/appState';
import { disk } from '@/lib/testing/fakeFiles';

import { exportMyData } from './dataExport';
import { deleteAccount } from './deleteAccount';
import { mayBeDeleted, notDeleted } from './deletionSent';

jest.mock(
  'expo-file-system',
  () =>
    jest.requireActual<typeof import('@/lib/testing/fakeFiles')>('@/lib/testing/fakeFiles')
      .fileSystemModule,
);
// Native too: the test runtime's Web Crypto stands in for it.
jest.mock('expo-crypto', () => ({ randomUUID: () => crypto.randomUUID() }));
jest.mock('expo-sharing', () => ({ shareAsync: jest.fn() }));
jest.mock('expo-file-system/legacy', () => ({ createDownloadResumable: jest.fn() }));
jest.mock('@/lib/supabase', () => {
  const session = { access_token: 'token-1', user: { id: 'user-a' } };
  const answer = () => Promise.resolve({ data: { session }, error: null });
  return {
    storedUserId: () => Promise.resolve('user-a'),
    supabase: {
      auth: { getSession: answer, refreshSession: answer, getUser: () => mockGetUser() as unknown },
    },
  };
});
const mockGetUser = jest.fn();

const share = jest.mocked(shareAsync);
const cancelled = jest.fn(() => Promise.resolve());
type Result = { status: number; body?: string; headers?: Record<string, string> } | undefined;

/** The next downloads write their body to the file and end like this. */
function downloads(next: () => Result | Promise<Result>): void {
  jest.mocked(createDownloadResumable).mockImplementation((_, uri) => {
    const downloadAsync = async () => {
      const result = await next();
      if (result) disk.put(uri, result.body ?? '{"schema_version":1}');
      return result && { uri, headers: {}, ...result };
    };
    return { downloadAsync, cancelAsync: cancelled } as never;
  });
}
const refusal = (status: number, code: string) => ({
  status,
  body: JSON.stringify({ error: { code, message: 'safe', request_id: 'req-7' } }),
});
const MINUTE = 60_000;
const tick = () => new Promise((next) => setTimeout(next, 0));

beforeEach(() => {
  disk.reset();
  jest.mocked(createDownloadResumable).mockReset();
  cancelled.mockClear();
  share.mockReset().mockResolvedValue(undefined);
  AppState.currentState = 'active';
  downloads(() => ({ status: 200 }));
});
afterEach(() => jest.restoreAllMocks());

describe('exportMyData', () => {
  it('export streams GET /v1/me/export to a cache file and opens the share sheet, then deletes the file', async () => {
    const NOW = Date.parse('2026-12-25T10:00:00Z');
    const clock = jest.spyOn(Date, 'now').mockReturnValue(NOW);
    const app = mockAppState();
    const stop = keepSharedFilesClear();
    let shared: string[] = [];
    share.mockImplementation(async () => {
      shared = [...disk.files.keys()];
    });
    await exportMyData();

    const [url, uri, options] = jest.mocked(createDownloadResumable).mock.calls[0] ?? [];
    expect(url).toMatch(/\/v1\/me\/export$/);
    expect(options?.headers).toMatchObject({ authorization: 'Bearer token-1' });
    // A neutral name in the private cache.
    expect(uri).toMatch(/^file:\/\/cache\/data-export\/[0-9a-f-]{36}\/spendish-data\.json$/);
    expect(shared).toEqual([uri]);
    expect(share).toHaveBeenCalledWith(
      uri,
      expect.objectContaining({ mimeType: 'application/json' }),
    );
    // The app that got it may still be reading, so it goes a little later.
    expect([...disk.files.keys()]).toEqual([uri]);
    clock.mockReturnValue(NOW + 9 * MINUTE);
    app.change('active');
    expect(disk.files.size).toBe(1);
    clock.mockReturnValue(NOW + 10 * MINUTE);
    app.change('active');
    expect(disk.files.size).toBe(0);
    stop();
  });

  it('a new export replaces the last file, and leaving the phone deletes it at once', async () => {
    await exportMyData();
    const [first] = disk.files.keys();
    await exportMyData();
    expect(disk.files.size).toBe(1);
    expect(disk.files.has(first ?? '')).toBe(false);
    // Closing Settings is not leaving.
    cancelSharing();
    expect(disk.files.size).toBe(1);
    forgetSharedFiles();
    expect(disk.files.size).toBe(0);
  });

  it('says why the API refused, shares nothing and keeps nothing', async () => {
    downloads(() => refusal(500, 'internal_error'));
    await expect(exportMyData()).rejects.toMatchObject({
      code: 'internal_error',
      requestId: 'req-7',
    });
    expect(share).not.toHaveBeenCalled();
    expect(disk.files.size).toBe(0);
  });

  it('keeps no part of a file when the connection drops or the phone is full', async () => {
    downloads(() => Promise.reject(new Error('unexpected end of stream')));
    disk.put('file://cache/data-export/left/spendish-data.json', '{"sch');
    await expect(exportMyData()).rejects.toMatchObject({ code: 'network' });
    downloads(() => Promise.reject(new Error('write failed: ENOSPC')));
    await expect(exportMyData()).rejects.toMatchObject({ code: 'storage_full' });
    cancelSharing();
    expect(disk.files.size).toBe(0);
  });

  it('deletes the file at once when the share menu cannot open', async () => {
    share.mockRejectedValue(new Error('no activity'));
    await expect(exportMyData()).rejects.toThrow('no activity');
    expect(disk.files.size).toBe(0);
    // And the next one can start.
    share.mockResolvedValue(undefined);
    await expect(exportMyData()).resolves.toBeUndefined();
  });

  it('runs once for a double tap', async () => {
    await Promise.all([exportMyData(), exportMyData()]);
    expect(createDownloadResumable).toHaveBeenCalledTimes(1);
    expect(share).toHaveBeenCalledTimes(1);
  });

  it('cancelled, also by a sign-out: stops the download, shares nothing, says nothing', async () => {
    let finish = (_: Result) => undefined as void;
    downloads(() => new Promise<Result>((resolve) => (finish = resolve)));
    const running = exportMyData();
    await tick();
    cancelSharing();
    expect(cancelled).toHaveBeenCalledTimes(1);
    finish({ status: 200 }); // It was all here just before.
    await expect(running).resolves.toBeUndefined();
    expect(share).not.toHaveBeenCalled();
    expect(disk.files.size).toBe(0);
  });

  it('waits for the user to come back before it opens the share menu', async () => {
    const app = mockAppState();
    const stop = keepSharedFilesClear();
    AppState.currentState = 'background';
    const running = exportMyData();
    await tick();
    expect(share).not.toHaveBeenCalled();
    app.change('active');
    await running;
    expect(share).toHaveBeenCalledTimes(1);
    stop();
  });
});

describe('keepSharedFilesClear', () => {
  const LEFT = 'file://cache/data-export/a/spendish-data.json';

  it('deletes what was left behind at the start and on every return, until stopped', () => {
    const app = mockAppState();
    disk.put(LEFT, '{}');
    const stop = keepSharedFilesClear();
    expect(disk.files.size).toBe(0);
    disk.put(LEFT, '{}');
    app.change('active');
    expect(disk.files.size).toBe(0);
    stop();
    expect(app.listeners.size).toBe(0);
  });

  it('leaves a file alone while it is fetched, and deletes an old one behind an open menu', async () => {
    const app = mockAppState();
    const stop = keepSharedFilesClear();
    let closeMenu = () => undefined as void;
    share.mockReturnValue(new Promise<void>((resolve) => (closeMenu = resolve)));
    let finish = (_: Result) => undefined as void;
    downloads(() => new Promise<Result>((resolve) => (finish = resolve)));
    const running = exportMyData();
    await tick();
    disk.put(LEFT, '{"sch');
    app.change('active');
    expect(disk.files.size).toBe(1);

    const clock = jest.spyOn(Date, 'now');
    finish({ status: 200 });
    await tick();
    expect(share).toHaveBeenCalledTimes(1);
    clock.mockReturnValue(Date.now() + 10 * MINUTE);
    app.change('active');
    expect(disk.files.size).toBe(0);
    closeMenu();
    await running;
    stop();
  });
});

describe('deleteAccount', () => {
  const answer = (status: number, body: unknown = null) => {
    globalThis.fetch = jest.fn(() =>
      Promise.resolve(new Response(body === null ? null : JSON.stringify(body), { status })),
    ) as unknown as typeof fetch;
  };
  const error = (code: string) => ({ error: { code, message: 'safe', request_id: 'req-8' } });

  it('sends DELETE /v1/me and is done on 204', async () => {
    answer(204);
    await expect(deleteAccount('user-a')).resolves.toBe('deleted');
    const [url, init] = jest.mocked(fetch).mock.calls[0] ?? [];
    expect(url).toMatch(/\/v1\/me$/);
    expect(init?.method).toBe('DELETE');
  });

  it('asks for a fresh sign-in when the API does, and passes on any other failure', async () => {
    mockGetUser.mockResolvedValue({ data: { user: { id: 'user-a' } }, error: null });
    answer(403, error('reauth_required'));
    await expect(deleteAccount('user-a')).resolves.toBe('reauth_required');
    answer(500, error('internal_error'));
    await expect(deleteAccount('user-a')).rejects.toBeInstanceOf(ApiError);
  });

  it('is done when the API asks for a sign-in to an account that is gone', async () => {
    const gone = new AuthApiError('no', 403, 'user_not_found');
    mockGetUser.mockResolvedValue({ data: { user: null }, error: gone });
    answer(403, error('reauth_required'));
    await expect(deleteAccount('user-a')).resolves.toBe('deleted');
  });

  it.each([
    ['no connection', new AuthRetryableFetchError('failed', 0)],
    ['a failing service', new AuthRetryableFetchError('failed', 503)],
    ['a refusal for another reason', new AuthApiError('no', 429, 'over_request_rate_limit')],
  ])('does not guess whether the account is gone: %s', async (_, unclear) => {
    mockGetUser.mockResolvedValue({ data: { user: null }, error: unclear });
    answer(403, error('reauth_required'));
    await expect(deleteAccount('user-a')).rejects.toMatchObject({ code: 'network', status: 0 });
  });

  it('knows when the account may be gone: from the request until a refusal', async () => {
    notDeleted();
    const failing = async (status: number, code: string) => {
      answer(status, error(code));
      await expect(deleteAccount('user-a')).rejects.toBeInstanceOf(ApiError);
      return mayBeDeleted('user-a');
    };
    expect(await failing(429, 'rate_limited')).toBe(false);
    // Begun, perhaps, and then finished by the server itself.
    expect(await failing(500, 'internal_error')).toBe(true);
    // Says nothing about the request before it.
    expect(await failing(429, 'rate_limited')).toBe(true);
    expect(mayBeDeleted('user-b')).toBe(false);

    mockGetUser.mockResolvedValue({ data: { user: { id: 'user-a' } }, error: null });
    answer(403, error('reauth_required'));
    await deleteAccount('user-a');
    expect(mayBeDeleted('user-a')).toBe(false);
  });

  it('is never sent as another user', async () => {
    answer(204);
    await expect(deleteAccount('user-b')).rejects.toMatchObject({ code: 'unauthorized' });
    expect(fetch).not.toHaveBeenCalled();
  });
});
