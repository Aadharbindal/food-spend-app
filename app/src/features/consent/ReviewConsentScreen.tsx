import { useFocusEffect } from 'expo-router';
import { useCallback, type ReactNode } from 'react';
import { BackHandler } from 'react-native';

import { useAuthGate } from '@/features/auth/AuthGate';
import { WayOutScreen } from '@/features/settings/WayOutScreen';
import { errorCopy, ApiError } from '@/lib/errors';

import { ConsentForm } from './ConsentForm';
import { ConsentNotSaved, SavingConsent } from './ConsentNotSaved';

/**
 * Consent for a signed-in user: none on file, a changed notice, or one the API asks for in the
 * middle (403 `consent_required`). The app stays closed behind it, so the back button leaves the
 * app instead of going around it. Two ways out need no consent (`WayOutScreen`).
 */
export function ReviewConsentScreen() {
  useFocusEffect(
    useCallback(() => {
      const back = BackHandler.addEventListener('hardwareBackPress', () => {
        BackHandler.exitApp();
        return true;
      });
      return () => back.remove();
    }, []),
  );
  return <WayOutScreen>{(wayOut) => <Review wayOut={wayOut} />}</WayOutScreen>;
}

function Review({ wayOut }: { wayOut: ReactNode }) {
  const { consent, agree, retryConsent, signOut } = useAuthGate();
  const leave = () => void signOut();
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
