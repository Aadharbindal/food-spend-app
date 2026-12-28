import type { QueryClient } from '@tanstack/react-query';

import { clearPendingConsent } from '@/features/consent/pendingConsent';
import { forgetExport } from '@/features/settings/dataExport';
import { forgetBudget } from '@/lib/budget';
import { clearPdfCache } from '@/lib/pdfCache';
import { forgetName } from '@/lib/profileName';
import { sampleMode } from '@/lib/sampleMode';

import { signOutOfGoogle } from './google';
import { typedEmail } from './typedEmail';
import type { UserGone } from './useSession';

/**
 * Takes what is a user's off this phone when they leave: by "Sign out", by deleting their account,
 * because their session ended, or because someone else signed in. The session itself goes by its own
 * way (lib/session). Their name and budget wait for them (phoneStore) unless the account is deleted.
 */
export function forgetUser(queryClient: QueryClient, gone: UserGone): void {
  void clearPendingConsent().catch(() => undefined);
  if (gone === 'deleted') {
    void Promise.allSettled([forgetName(), forgetBudget()]);
  }
  void signOutOfGoogle();
  typedEmail.forget();
  sampleMode.end();
  clearPdfCache();
  forgetExport();
  if (gone !== 'replaced') {
    queryClient.clear();
  } else {
    // Screens may still be showing the last user's rows: a reset empties them at once.
    queryClient.getMutationCache().clear();
    void queryClient.resetQueries();
  }
}
