/**
 * The free host puts our server to sleep when nobody uses it. Waking takes a minute or more, in
 * which the host lets a request wait or answers 502. So the app wakes the server as soon as it
 * opens, before the user has something to send, and asks until it is up.
 */
import { useSyncExternalStore } from 'react';

import { config } from './config';
import { isServerDown } from './errors';
import { signalOrTimeout } from './timeout';

/** The host lets it sleep after 15 minutes without a request. */
export const AWAKE_FOR_MS = 10 * 60_000;
/** A server that is awake has answered by then. */
export const SLOW_AFTER_MS = 3_000;
/** The pause before the next question while the host says that the server is not up. */
export const ASK_AGAIN_MS = 5_000;
/** A server that is not up by then is not just waking. */
export const GIVE_UP_AFTER_MS = 4 * 60_000;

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
  const giveUpAt = Date.now() + GIVE_UP_AFTER_MS;
  try {
    let status = await healthStatus();
    while (isServerDown(status) && Date.now() + ASK_AGAIN_MS < giveUpAt) {
      await new Promise((resolve) => setTimeout(resolve, ASK_AGAIN_MS));
      status = await healthStatus();
    }
    if (status < 500) answeredAt = Date.now();
  } catch {
    // Nobody asked for this request. The user's own says what is wrong, if it fails too.
  } finally {
    clearTimeout(slow);
    waking = false;
    setStarting(false);
  }
}

async function healthStatus(): Promise<number> {
  const { status } = await fetch(`${config.apiUrl}/v1/health`, {
    headers: { 'X-App-Version': config.appVersion },
    signal: signalOrTimeout(undefined),
  });
  return status;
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
