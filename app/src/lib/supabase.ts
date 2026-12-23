import { createClient, processLock } from '@supabase/supabase-js';
import { AppState } from 'react-native';

import type { Database } from '@/types/database';

import { config } from './config';
import { LargeSecureStore } from './sessionStore';

/**
 * The app's one Supabase client. Reads go straight to Postgres under RLS with the user's
 * session (spec 7.3); writes go through the API (`apiFetch`).
 *
 * The session is kept encrypted by `LargeSecureStore`. `processLock` serialises auth work
 * inside this JS process (React Native has no Web Locks API). There is no URL to read a
 * session from: sign-in is OTP and Google ID token.
 */
export const supabase = createClient<Database>(config.supabaseUrl, config.supabaseAnonKey, {
  auth: {
    storage: new LargeSecureStore(),
    autoRefreshToken: true,
    persistSession: true,
    detectSessionInUrl: false,
    lock: processLock,
  },
});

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
