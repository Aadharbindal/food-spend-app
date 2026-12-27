/**
 * The free host puts our server to sleep when nobody uses it, and its next request waits about a
 * minute. So the app wakes it as soon as it opens, before the user has something to send.
 */
import { useSyncExternalStore } from 'react';

import { config } from './config';
import { signalOrTimeout } from './timeout';

/** The host lets it sleep after 15 minutes without a request. */
export const AWAKE_FOR_MS = 10 * 60_000;
/** A server that is awake has answered by then. */
export const SLOW_AFTER_MS = 3_000;

let answeredAt: number | null = null;
let waking = false;
let starting = false;
const listeners = new Set<() => void>();

/** Asks the server for a sign of life, unless it gave one lately or is being asked just now. */
export function wakeServer(): void {
  if (waking || (answeredAt !== null && Date.now() - answeredAt < AWAKE_FOR_MS)) return;
  waking = true;
  void ask();
}

async function ask(): Promise<void> {
  const slow = setTimeout(() => setStarting(true), SLOW_AFTER_MS);
  try {
    const response = await fetch(`${config.apiUrl}/v1/health`, {
      headers: { 'X-App-Version': config.appVersion },
      signal: signalOrTimeout(undefined),
    });
    // A 5xx is the host's own answer for a server that is not up.
    if (response.status < 500) answeredAt = Date.now();
  } catch {
    // Nobody asked for this request. The user's own says what is wrong, if it fails too.
  } finally {
    clearTimeout(slow);
    waking = false;
    setStarting(false);
  }
}

function setStarting(next: boolean): void {
  if (starting === next) return;
  starting = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Whether the server is taking its time to wake up. */
export function useServerStarting(): boolean {
  return useSyncExternalStore(subscribe, () => starting);
}
