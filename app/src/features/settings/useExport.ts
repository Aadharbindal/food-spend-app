import { useCallback, useEffect, useRef, useState } from 'react';

import { cancelSharing } from '@/lib/sharedFile';

import { exportMyData } from './dataExport';

type ExportState = { at: 'idle' } | { at: 'preparing' } | { at: 'failed'; error: unknown };

/** "Export my data" as a screen sees it. */
export function useExport() {
  const [state, setState] = useState<ExportState>({ at: 'idle' });
  /** The latest try: an earlier one, cancelled since, has nothing more to say. */
  const latest = useRef<object | null>(null);

  const start = useCallback(async () => {
    if (latest.current !== null) return;
    const mine = {};
    latest.current = mine;
    setState({ at: 'preparing' });
    let next: ExportState = { at: 'idle' };
    try {
      await exportMyData();
    } catch (error) {
      next = { at: 'failed', error };
    }
    if (latest.current !== mine) return;
    latest.current = null;
    setState(next);
  }, []);

  const close = useCallback(() => {
    latest.current = null;
    cancelSharing();
    setState({ at: 'idle' });
  }, []);

  // The screen is gone, so nobody waits for the file.
  useEffect(
    () => () => {
      latest.current = null;
      cancelSharing();
    },
    [],
  );
  return { state, start, close };
}
