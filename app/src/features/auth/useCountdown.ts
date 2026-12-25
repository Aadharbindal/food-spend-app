import { useEffect, useState } from 'react';

const TICK_MS = 1000;

/**
 * Whole seconds left until `until` (epoch ms), counting down to 0. It reads the clock on every
 * tick, so time spent in another app (reading the code) counts too.
 */
export function useCountdown(until: number): number {
  const [now, setNow] = useState(() => Date.now());
  const over = now >= until;
  useEffect(() => {
    if (over) return;
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, [over, until]);
  return Math.max(0, Math.ceil((until - now) / 1000));
}
