import type { QueryClient } from '@tanstack/react-query';

import { clearPendingConsent } from '@/features/consent/pendingConsent';
import { amountsHidden } from '@/lib/amountsHidden';
import { forgetBudget } from '@/lib/budget';
import { forgetGoal } from '@/lib/goal';
import { forgetInboundAddress } from '@/lib/inboundAddress';
import { clearPdfCache } from '@/lib/pdfCache';
import { forgetSettings } from '@/lib/phoneSettings';
import { forgetName } from '@/lib/profileName';
import { forgetQuietWeeks } from '@/lib/quietWeeks';
import { stopReminder } from '@/lib/reminder';
import { sampleMode } from '@/lib/sampleMode';
import { forgetSharedFiles } from '@/lib/sharedFile';

import { signOutOfGoogle } from './google';
import { typedEmail } from './typedEmail';
import type { UserGone } from './useSession';

/**
 * Takes what is a user's off this phone when they leave: by "Sign out", by deleting their account,
 * because their session ended, or because someone else signed in. The session itself goes by its own
 * way (lib/session). Their name, budget, goal, address for
 * order emails and settings wait for them (phoneStore) unless the
 * account is deleted.
 */
export function forgetUser(queryClient: QueryClient, gone: UserGone): void {
  void clearPendingConsent().catch(() => undefined);
  if (gone === 'deleted') {
    void Promise.allSettled([
      forgetName(),
      forgetBudget(),
      forgetGoal(),
      forgetInboundAddress(),
      forgetQuietWeeks(),
      forgetSettings(),
    ]);
  }
  void signOutOfGoogle();
  typedEmail.forget();
  sampleMode.end();
  amountsHidden.set(false);
  void stopReminder();
  clearPdfCache();
  forgetSharedFiles();
  if (gone !== 'replaced') {
    queryClient.clear();
  } else {
    // Screens may still be showing the last user's rows: a reset empties them at once.
    queryClient.getMutationCache().clear();
    void queryClient.resetQueries();
  }
}
