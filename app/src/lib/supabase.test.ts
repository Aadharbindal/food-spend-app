import { createClient } from '@supabase/supabase-js';
import { AppState } from 'react-native';

import { config } from './config';
import { LargeSecureStore } from './sessionStore';
import { forgetStoredSession, storedAccount, storedUserId, supabase } from './supabase';

// supabase.ts runs at import time, so each mock keeps its own state inside its factory and the
// test reads it back through the mocked modules.
jest.mock('@supabase/supabase-js', () => ({
  processLock: 'process-lock',
  createClient: jest.fn(() => ({
    auth: { startAutoRefresh: jest.fn(), stopAutoRefresh: jest.fn() },
  })),
}));
const mockGetItem = jest.fn();
const mockRemoveItem = jest.fn();
jest.mock('./sessionStore', () => ({
  LargeSecureStore: jest.fn(function (this: Record<string, unknown>) {
    this.getItem = (key: string) => mockGetItem(key);
    this.removeItem = (key: string) => mockRemoveItem(key);
  }),
}));
// supabase.ts uses only AppState from React Native.
jest.mock('react-native', () => ({
  AppState: { addEventListener: jest.fn(() => ({ remove: jest.fn() })) },
}));

function appStateBecomes(state: string): void {
  for (const [, listener] of jest.mocked(AppState.addEventListener).mock.calls) {
    (listener as (next: string) => void)(state);
  }
}

describe('supabase', () => {
  it('creates the client with the encrypted session store and no URL session', () => {
    expect(createClient).toHaveBeenCalledTimes(1);
    expect(createClient).toHaveBeenCalledWith(config.supabaseUrl, config.supabaseAnonKey, {
      auth: {
        storage: expect.any(LargeSecureStore),
        storageKey: 'spendish-session',
        autoRefreshToken: true,
        persistSession: true,
        detectSessionInUrl: false,
        lock: 'process-lock',
      },
      db: { retry: false },
      global: { fetch: expect.any(Function) },
    });
  });

  it('refreshes tokens only while the app is in the foreground', () => {
    expect(AppState.addEventListener).toHaveBeenCalledTimes(1);
    expect(AppState.addEventListener).toHaveBeenCalledWith('change', expect.any(Function));
    appStateBecomes('active');
    expect(supabase.auth.startAutoRefresh).toHaveBeenCalledTimes(1);
    appStateBecomes('background');
    appStateBecomes('inactive');
    expect(supabase.auth.stopAutoRefresh).toHaveBeenCalledTimes(2);
    expect(supabase.auth.startAutoRefresh).toHaveBeenCalledTimes(1);
  });

  it('gives every request a time limit, unless the caller brings its own signal', async () => {
    const fetchMock = jest.fn().mockResolvedValue(new Response());
    globalThis.fetch = fetchMock;
    const limited = jest.mocked(createClient).mock.calls[0]?.[2]?.global?.fetch;
    await limited?.('http://127.0.0.1/auth', { method: 'POST' });
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
      method: 'POST',
      signal: expect.any(AbortSignal),
    });
    const own = new AbortController().signal;
    await limited?.('http://127.0.0.1/auth', { signal: own });
    expect(fetchMock.mock.calls[1]?.[1].signal).toBe(own);
  });

  it('keeps every answer out of the HTTP cache on the disk, and the headers of the request', async () => {
    const fetchMock = jest.fn().mockResolvedValue(new Response());
    globalThis.fetch = fetchMock;
    const send = jest.mocked(createClient).mock.calls[0]?.[2]?.global?.fetch;
    await send?.('http://127.0.0.1/rest/v1/orders', { headers: { Authorization: 'Bearer token' } });
    await send?.('http://127.0.0.1/rest/v1/orders');
    const sent = fetchMock.mock.calls.map(([, init]) => new Headers(init.headers));
    expect(sent.map((headers) => headers.get('Cache-Control'))).toEqual(['no-store', 'no-store']);
    expect(sent[0]?.get('Authorization')).toBe('Bearer token');
  });

  it('takes the stored session off the phone', async () => {
    await forgetStoredSession();
    expect(mockRemoveItem).toHaveBeenCalledWith('spendish-session');
  });

  it.each([
    [JSON.stringify({ access_token: 'x', user: { id: 'user-a' } }), 'user-a'],
    [null, null],
    ['not json', null],
    [JSON.stringify({ user: null }), null],
  ])('reads the stored session’s user from %p', async (stored, userId) => {
    mockGetItem.mockResolvedValue(stored);
    await expect(storedUserId()).resolves.toBe(userId);
    expect(mockGetItem).toHaveBeenCalledWith('spendish-session');
  });

  it('reads the stored account: its address and how it was made', async () => {
    const user = {
      id: 'user-a',
      email: 'a@example.com',
      created_at: '2026-12-28T10:00:00Z',
      app_metadata: { provider: 'google' },
      user_metadata: { password_set: true },
    };
    mockGetItem.mockResolvedValue(JSON.stringify({ user }));
    await expect(storedAccount()).resolves.toEqual({
      id: 'user-a',
      email: 'a@example.com',
      provider: 'google',
      createdAt: Date.UTC(2026, 11, 28, 10),
      hasPassword: true,
    });
    mockGetItem.mockResolvedValue(JSON.stringify({ user: { id: 'user-a' } }));
    await expect(storedAccount()).resolves.toEqual({
      id: 'user-a',
      email: null,
      provider: null,
      createdAt: null,
      hasPassword: false,
    });
  });
});
