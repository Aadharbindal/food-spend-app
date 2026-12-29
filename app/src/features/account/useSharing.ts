import { useCallback, useEffect, useRef, useState } from 'react';

import { cancelSharing } from '@/lib/sharedFile';

export type Sharing = {
  busy: boolean;
  /** Why the last try gave no file; null when it did, or when there was none yet. */
  error: unknown;
  start: () => Promise<void>;
};

/** Makes a file for the share menu while the screen is there; whoever leaves it wants no file. */
export function useSharing(share: () => Promise<void>): Sharing {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const running = useRef(false);
  useEffect(
    () => () => {
      if (running.current) cancelSharing();
    },
    [],
  );
  const start = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    await share().catch(setError);
    running.current = false;
    setBusy(false);
  }, [share]);
  return { busy, error, start };
}
