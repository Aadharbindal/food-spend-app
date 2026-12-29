import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { askForDeviceLock } from '@/lib/deviceLock';
import { useCovered } from '@/ui/motion/curtain';
import { tokens } from '@/ui/tokens';

export type AppLock = {
  /** `reading`: whether there is a lock is not known yet. `away`: the app is in the background. */
  state: 'open' | 'locked' | 'reading' | 'away';
  /** The phone's check was cancelled or failed. */
  refused: boolean;
  unlock: () => Promise<void>;
};

/**
 * Whether the app may be seen. It locks when it is opened and after a minute away.
 * @param enabled whether the user has turned the lock on; undefined while that is being read
 * @param open whether they have just signed in, which says who they are
 */
export function useAppLock(enabled: boolean | undefined, open: boolean): AppLock {
  const [passed, setPassed] = useState(open);
  const [away, setAway] = useState(false);
  const [refused, setRefused] = useState(false);
  const covered = useCovered();
  // Whoever turns it on is in already.
  if (enabled === false && !passed) setPassed(true);

  const left = useRef<number | null>(null);
  useEffect(() => {
    const change = AppState.addEventListener('change', (state) => {
      if (state === 'background') {
        left.current = Date.now();
        setAway(true);
      } else if (state === 'active' && left.current !== null) {
        const gone = Date.now() - left.current;
        left.current = null;
        setAway(false);
        // Below zero: somebody has put the phone's clock back.
        if (gone < 0 || gone > tokens.motion.lockAfter) setPassed(false);
      }
    });
    return () => change.remove();
  }, []);

  const unlock = useCallback(async () => {
    setRefused(false);
    const answer = await askForDeviceLock('Unlock Spendish');
    // A phone that has lost its lock has nothing left to ask for.
    if (answer === 'refused') setRefused(true);
    else setPassed(true);
  }, []);

  const locked = enabled === true && !passed;
  // Once by itself, as soon as there is somebody to ask; after that they press the button.
  const asks = locked && !covered && !away;
  const asked = useRef(false);
  useEffect(() => {
    if (!locked) asked.current = false;
    if (!asks || asked.current) return;
    asked.current = true;
    void unlock();
  }, [locked, asks, unlock]);

  const state =
    enabled === undefined ? 'reading' : locked ? 'locked' : enabled && away ? 'away' : 'open';
  return { state, refused, unlock };
}
