import { QueryClient } from '@tanstack/react-query';

import { ApiError } from './errors';

const MAX_RETRIES = 2;

/** Tries again only what may pass next time: a lost connection or a failure on the server. */
export function shouldRetry(failures: number, error: unknown): boolean {
  if (failures >= MAX_RETRIES || !(error instanceof ApiError)) return false;
  return error.code === 'network' || error.status >= 500;
}

/**
 * The app's query client. The auth gate empties it when the user changes.
 *
 * Without a connection a read is tried and fails, so a screen can say so; the default would leave
 * it waiting without a word. Everything on screen is read again once the connection is back.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: shouldRetry, networkMode: 'always', refetchOnReconnect: true },
    },
  });
}
