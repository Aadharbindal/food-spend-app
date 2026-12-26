import { useEffect, useState } from 'react';

const TICK_MS = 1000;

/**
 * Whole seconds left of a wait that began at `since` (epoch ms), counting down to 0. It reads the
 * clock on every tick, so time spent in another app (reading the code) counts too. A clock set
 * back to before the start ends the wait: how much is left is not known. For a new wait, mount
 * the component again (`key`).
 */
export function useCountdown(since: number, lengthMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  const until = since + lengthMs;
  const over = now < since || now >= until;
  useEffect(() => {
    if (over) return;
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, [over]);
  return over ? 0 : Math.ceil((until - now) / 1000);
}
