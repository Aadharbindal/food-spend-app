import { z } from 'zod';

import { version } from '../../package.json';

/**
 * The app's runtime settings, validated once at start-up.
 *
 * The URLs and the Supabase anon (publishable) key are public build-time values: Expo inlines
 * `process.env.EXPO_PUBLIC_*` into the bundle, so they are read by their literal names below and
 * must never hold a secret. The app version is package.json `version`, the same value
 * app.config.ts gives the native build; the API compares it with MIN_APP_VERSION, so it must be
 * MAJOR.MINOR.PATCH.
 */
export type AppConfig = {
  supabaseUrl: string;
  supabaseAnonKey: string;
  apiUrl: string;
  /** Google's OAuth *Web* client ID. Without one there is no Google sign-in in the app. */
  googleWebClientId?: string;
  appVersion: string;
};

type PublicEnv = Record<
  'EXPO_PUBLIC_SUPABASE_URL' | 'EXPO_PUBLIC_SUPABASE_ANON_KEY' | 'EXPO_PUBLIC_API_URL',
  string | undefined
> & { EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID?: string | undefined };

const httpUrl = z.url({ protocol: /^https?$/ }).transform((url) => url.replace(/\/+$/, ''));

const schema = z.object({
  EXPO_PUBLIC_SUPABASE_URL: httpUrl,
  EXPO_PUBLIC_SUPABASE_ANON_KEY: z.string().min(1),
  EXPO_PUBLIC_API_URL: httpUrl,
  // Optional: `NAME=` in .env means "not set", like leaving the line out.
  EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID: z
    .union([z.literal(''), z.string().regex(/^[\w-]+\.apps\.googleusercontent\.com$/)])
    .optional(),
  appVersion: z.string().regex(/^\d{1,6}\.\d{1,6}\.\d{1,6}$/),
});

/** Validates the settings. The error names the bad settings only, never their values. */
export function parseConfig(env: PublicEnv, appVersion: string | undefined): AppConfig {
  const result = schema.safeParse({ ...env, appVersion });
  if (!result.success) {
    const names = [...new Set(result.error.issues.map((issue) => String(issue.path[0])))];
    throw new Error(`Invalid app configuration: ${names.join(', ')}`);
  }
  const parsed = result.data;
  return {
    supabaseUrl: parsed.EXPO_PUBLIC_SUPABASE_URL,
    supabaseAnonKey: parsed.EXPO_PUBLIC_SUPABASE_ANON_KEY,
    apiUrl: parsed.EXPO_PUBLIC_API_URL,
    ...(parsed.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID
      ? { googleWebClientId: parsed.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID }
      : {}),
    appVersion: parsed.appVersion,
  };
}

export const config: AppConfig = parseConfig(
  {
    EXPO_PUBLIC_SUPABASE_URL: process.env.EXPO_PUBLIC_SUPABASE_URL,
    EXPO_PUBLIC_SUPABASE_ANON_KEY: process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY,
    EXPO_PUBLIC_API_URL: process.env.EXPO_PUBLIC_API_URL,
    EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID: process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID,
  },
  version,
);
