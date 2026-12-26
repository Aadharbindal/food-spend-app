import { useEffect } from 'react';

import { onForeground } from '@/lib/foreground';
import { takeShare } from '@/lib/shareIntake';
import { sweepQueue } from '@/lib/uploadQueue';

/**
 * At the start of the app and on every return, whoever is signed in: deletes what was abandoned and
 * takes what was shared. For the root layout.
 */
export function useShareIntake(): void {
  useEffect(() => {
    const look = () => {
      sweepQueue();
      void takeShare();
    };
    look();
    return onForeground(look);
  }, []);
}
