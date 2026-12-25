/** How long one request may take when the caller passes no `signal` of its own. */
export const DEFAULT_TIMEOUT_MS = 30_000;

/** The caller's own signal, or a fresh timeout: a request must never hang for ever. */
export function signalOrTimeout(signal: AbortSignal | null | undefined): AbortSignal {
  return signal ?? AbortSignal.timeout(DEFAULT_TIMEOUT_MS);
}
