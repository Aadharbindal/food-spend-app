/** The words of Settings that depend on the account. */
import { describeError, toApiError } from '@/lib/errors';
import { formatCount } from '@/lib/format';

import type { AccountCounts } from './queries';

/** What deleting the account removes; in general words while the numbers are not known. */
export function whatGoes(counts: AccountCounts | undefined): string {
  const things =
    counts === undefined
      ? 'Your orders, invoices and PDFs'
      : [
          formatCount(counts.orders, 'order'),
          formatCount(counts.invoices, 'invoice'),
          formatCount(counts.pdfs, 'PDF'),
        ].join(', ');
  return `${things}, your corrections and your sign-in go for good. This can’t be undone.`;
}

/** What remains (section 7 of the privacy notice). */
export const WHAT_STAYS =
  'For a limited time we keep proof that you agreed to the notice, security and access logs, a record of this deletion, and backups. The privacy notice says how long.';

/** A session does not say whether it was a password or a code, so neither do we. */
export function signedInWith(provider: string | null): string {
  return provider === 'google' ? 'Signed in with Google' : 'Signed in with your email';
}

/** Why there is no export. The app's own words for a full phone speak of choosing a file. */
export function exportProblem(error: unknown): string {
  return toApiError(error).code === 'storage_full'
    ? 'Your phone is out of space. Free up some space, then try again.'
    : describeError(error);
}
