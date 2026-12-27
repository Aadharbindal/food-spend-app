import type { QueryClient } from '@tanstack/react-query';

import { clearPendingConsent } from '@/features/consent/pendingConsent';
import { forgetExport } from '@/features/settings/dataExport';
import { clearPdfCache } from '@/lib/pdfCache';
import { forgetName } from '@/lib/profileName';

import { signOutOfGoogle } from './google';

/**
 * Takes everything of a user off this phone when they leave: by "Sign out", by deleting their
 * account, because their session ended, or because someone else signed in. The session itself goes
 * by its own way (lib/session).
 */
export function forgetUser(queryClient: QueryClient, next: 'nobody' | 'another user'): void {
  void clearPendingConsent().catch(() => undefined);
  void forgetName().catch(() => undefined);
  void signOutOfGoogle();
  clearPdfCache();
  forgetExport();
  if (next === 'nobody') {
    queryClient.clear();
  } else {
    // Screens may still be showing the last user's rows: a reset empties them at once.
    queryClient.getMutationCache().clear();
    void queryClient.resetQueries();
  }
}
