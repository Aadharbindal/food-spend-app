/**
 * How long one request may take when the caller passes no `signal` of its own: a sleeping server
 * needs about a minute to answer the first one (`serverWake`).
 */
export const DEFAULT_TIMEOUT_MS = 90_000;

/** The caller's own signal, or a fresh timeout: a request must never hang for ever. */
export function signalOrTimeout(signal: AbortSignal | null | undefined): AbortSignal {
  return signal ?? AbortSignal.timeout(DEFAULT_TIMEOUT_MS);
}

/** What `work` gives, or `late` when it takes longer. The work itself goes on. */
export async function within<T, Late>(work: Promise<T>, ms: number, late: Late): Promise<T | Late> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<Late>((resolve) => {
    timer = setTimeout(() => resolve(late), ms);
  });
  try {
    return await Promise.race([work, limit]);
  } finally {
    clearTimeout(timer);
  }
}
