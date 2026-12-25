import { useFocusEffect } from 'expo-router';
import { useCallback, type ReactNode } from 'react';
import { BackHandler } from 'react-native';

import { useAuthGate } from '@/features/auth/AuthGate';
import { DeleteAccountSheet } from '@/features/settings/DeleteAccountSheet';
import { useAccount, useAccountCounts } from '@/features/settings/queries';
import { useDeleteAccount } from '@/features/settings/useDeleteAccount';
import { errorCopy, ApiError } from '@/lib/errors';
import { TextLink } from '@/ui/primitives/TextLink';
import { ScreenWithSheet } from '@/ui/ScreenWithSheet';

import { ConsentForm } from './ConsentForm';
import { ConsentNotSaved, SavingConsent } from './ConsentNotSaved';

/**
 * Consent for a signed-in user: none on file, a changed notice, or one the API asks for in the
 * middle (403 `consent_required`). The app stays closed behind it, so the back button leaves the
 * app instead of going around it. Two ways out need no consent: signing out, and deleting the
 * account, as the privacy notice promises (section 8).
 */
export function ReviewConsentScreen() {
  const account = useAccount().data ?? null;
  const counts = useAccountCounts();
  const deletion = useDeleteAccount(account?.id);

  useFocusEffect(
    useCallback(() => {
      const back = BackHandler.addEventListener('hardwareBackPress', () => {
        BackHandler.exitApp();
        return true;
      });
      return () => back.remove();
    }, []),
  );

  return (
    <ScreenWithSheet
      onCloseSheet={deletion.close}
      sheet={
        deletion.state.at === 'closed' ? null : (
          <DeleteAccountSheet
            deletion={deletion}
            email={account?.email ?? ''}
            counts={counts.data}
          />
        )
      }
    >
      <Review
        deleteLink={
          <TextLink label="Delete account" disabled={account === null} onPress={deletion.ask} />
        }
      />
    </ScreenWithSheet>
  );
}

function Review({ deleteLink }: { deleteLink: ReactNode }) {
  const { consent, agree, retryConsent, signOut } = useAuthGate();
  const leave = () => void signOut();
  const wayOut = (
    <>
      <TextLink label="Sign out" onPress={leave} />
      {deleteLink}
    </>
  );
  if (consent.outcome === 'sending') return <SavingConsent onSignOut={leave} />;
  if (consent.outcome === 'failed' && consent.error !== null) {
    return (
      <ConsentNotSaved
        error={consent.error}
        busy={consent.busy}
        onRetry={() => void retryConsent()}
        onSignOut={leave}
        wayOut={wayOut}
      />
    );
  }
  return (
    <ConsentForm
      {...WORDS[
        consent.outcome === 'never' || consent.outcome === 'outdated' ? consent.outcome : 'asked'
      ]}
      onAgree={agree}
      busy={consent.busy}
      wayOut={wayOut}
    />
  );
}

/** `asked`: the API wants a consent though one is on file, e.g. after an email change. */
const asked = errorCopy(new ApiError('consent_required', 403));
const WORDS = {
  never: { title: 'Your data, your call' },
  outdated: {
    title: 'We updated our privacy notice',
    body: 'Read what changed and agree to keep using the app. Nothing you uploaded is affected.',
  },
  asked: { title: asked.title, body: asked.body },
};
