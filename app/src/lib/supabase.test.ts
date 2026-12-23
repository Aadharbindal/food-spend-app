import { createClient } from '@supabase/supabase-js';
import { AppState } from 'react-native';

import { config } from './config';
import { LargeSecureStore } from './sessionStore';
import { supabase } from './supabase';

// supabase.ts runs at import time, so each mock keeps its own state inside its factory and the
// test reads it back through the mocked modules.
jest.mock('@supabase/supabase-js', () => ({
  processLock: 'process-lock',
  createClient: jest.fn(() => ({
    auth: { startAutoRefresh: jest.fn(), stopAutoRefresh: jest.fn() },
  })),
}));
jest.mock('./sessionStore', () => ({ LargeSecureStore: jest.fn() }));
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
        autoRefreshToken: true,
        persistSession: true,
        detectSessionInUrl: false,
        lock: 'process-lock',
      },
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
});
