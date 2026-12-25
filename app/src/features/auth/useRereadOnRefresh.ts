import type { Query, QueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import { supabase } from '@/lib/supabase';

/** Its last read failed, or the one under way has so far. */
const hasFailed = ({ state }: Query) => state.status === 'error' || state.fetchFailureCount > 0;

/**
 * Reads what is on screen and had failed once more when the client has a new token: it may have
 * failed for want of one.
 */
export function useRereadOnRefresh(queryClient: QueryClient): void {
  useEffect(() => {
    let reread: ReturnType<typeof setTimeout> | undefined;
    const { data } = supabase.auth.onAuthStateChange((event) => {
      if (event !== 'TOKEN_REFRESHED') return;
      clearTimeout(reread);
      // After this callback: the client holds its lock around it, and a read needs the token.
      reread = setTimeout(() => {
        void queryClient.refetchQueries({ type: 'active', predicate: hasFailed });
      }, 0);
    });
    return () => {
      clearTimeout(reread);
      data.subscription.unsubscribe();
    };
  }, [queryClient]);
}
