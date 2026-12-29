import { createClient, processLock } from '@supabase/supabase-js';
import { AppState } from 'react-native';
import { z } from 'zod';

import type { Database } from '@/types/database';

import { config } from './config';
import { withNoStore } from './noStore';
import { LargeSecureStore } from './sessionStore';
import { signalOrTimeout } from './timeout';

const SESSION_KEY = 'spendish-session';
const sessionStorage = new LargeSecureStore();

/**
 * The app's one Supabase client. Reads go straight to Postgres under RLS with the user's
 * session (spec 7.3); writes go through the API (`apiFetch`).
 *
 * The session is kept encrypted by `LargeSecureStore`. `processLock` serialises auth work
 * inside this JS process (React Native has no Web Locks API). supabase-js 2 calls the option
 * deprecated but still honours it; sign-out and the offline start rely on it, so it stays until
 * version 3 removes it (docs/M2-backlog.md). There is no URL to read a
 * session from: sign-in is OTP and Google ID token. Every request gives up after a while, so a
 * dead connection ends in an error a screen can show, and none leaves its answer on the disk.
 */
export const supabase = createClient<Database>(config.supabaseUrl, config.supabaseAnonKey, {
  auth: {
    storage: sessionStorage,
    storageKey: SESSION_KEY,
    autoRefreshToken: true,
    persistSession: true,
    detectSessionInUrl: false,
    lock: processLock,
  },
  // The query client decides what is tried again. Both together kept an offline start waiting for
  // most of a minute.
  db: { retry: false },
  global: {
    fetch: (input, init) =>
      fetch(input, {
        ...init,
        headers: withNoStore(init?.headers),
        signal: signalOrTimeout(init?.signal),
      }),
  },
});

const storedSession = z.object({
  user: z.object({
    id: z.string().min(1),
    email: z.string().optional(),
    created_at: z.string().optional(),
    app_metadata: z.object({ provider: z.string().optional() }).optional(),
    user_metadata: z.looseObject({}).optional(),
  }),
});

export type StoredAccount = {
  id: string;
  email: string | null;
  /** How the account was made: `google` or `email`. */
  provider: string | null;
  /** Epoch ms, or null when the session does not say. */
  createdAt: number | null;
  /** The user has chosen a password. */
  hasPassword: boolean;
};

/** Whether the account has a password, from what the app noted when it was chosen. */
export const hasPassword = (metadata: { password_set?: unknown } | undefined): boolean =>
  metadata?.password_set === true;

/**
 * The account of the session kept on this phone, or null. For a start without a connection: when
 * the access token has run out and cannot be refreshed, the client reports no session but keeps it
 * stored and refreshes it later, so the user is still signed in.
 */
export async function storedAccount(): Promise<StoredAccount | null> {
  const stored = await sessionStorage.getItem(SESSION_KEY);
  if (stored === null) return null;
  try {
    const { user } = storedSession.parse(JSON.parse(stored));
    const createdAt = Date.parse(user.created_at ?? '');
    return {
      id: user.id,
      email: user.email ?? null,
      provider: user.app_metadata?.provider ?? null,
      createdAt: Number.isNaN(createdAt) ? null : createdAt,
      hasPassword: hasPassword(user.user_metadata),
    };
  } catch {
    return null;
  }
}

/** The user of the session kept on this phone, or null. */
export async function storedUserId(): Promise<string | null> {
  return (await storedAccount())?.id ?? null;
}

/** Takes the session off this phone without the client, which may be waiting for the network. */
export function forgetStoredSession(): Promise<void> {
  return sessionStorage.removeItem(SESSION_KEY);
}

/**
 * Token refresh runs only while the app is in the foreground, as the Supabase React Native
 * guide asks: a background app gets no timers, and a refresh due meanwhile runs on return.
 */
AppState.addEventListener('change', (state) => {
  if (state === 'active') {
    void supabase.auth.startAutoRefresh();
  } else {
    void supabase.auth.stopAutoRefresh();
  }
});
