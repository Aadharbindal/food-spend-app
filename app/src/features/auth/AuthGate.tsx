import { useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  use,
  useEffect,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from 'react';

import { clearPendingConsent, savePendingConsent } from '@/features/consent/pendingConsent';
import { useConsentStatus, type ConsentStatus } from '@/features/consent/useConsentStatus';
import { useQueueOwner } from '@/features/upload/useQueueOwner';
import { appGate, type Blocks } from '@/lib/appGate';

import { signOutOfGoogle } from './google';
import { forgetStoredCode, useSentCode, type SentCode } from './useSentCode';
import { useRereadOnRefresh } from './useRereadOnRefresh';
import { useSession, type SessionState } from './useSession';

/**
 * Where the user stands:
 * - `starting`: what the phone keeps (the session, a code under way) is being read.
 * - `signedOut`: onboarding.
 * - `checking`: signed in; their consent is being sent or looked up.
 * - `sending`: as `checking`, for a user the app was opened with whose consent is on its way.
 * - `consent`: they have to accept the notice before going on.
 * - `consentFailed`: they accepted it, but the API could not record it.
 * - `ready`: the app is open.
 * - `update`: this version of the app is no longer served.
 */
export type GatePhase =
  | 'starting'
  | 'signedOut'
  | 'checking'
  | 'sending'
  | 'consent'
  | 'consentFailed'
  | 'ready'
  | 'update';

export function gatePhase(
  session: SessionState,
  blocks: Blocks,
  consent: ConsentStatus['outcome'],
): GatePhase {
  if (blocks.updateRequired) return 'update';
  if (session.status === 'loading') return 'starting';
  if (session.status === 'signedOut') return 'signedOut';
  if (consent === 'failed') return 'consentFailed';
  // After a sign-in that screen is still open and shows that it is busy.
  if (consent === 'sending') return session.restored ? 'sending' : 'checking';
  if (consent === 'checking') return 'checking';
  return consent === 'accepted' && !blocks.consentRequired ? 'ready' : 'consent';
}

export type AuthGate = {
  phase: GatePhase;
  /** The app's own screens exist: also behind a consent the API asked for in the middle. */
  mainOpen: boolean;
  /** The last session ended by itself, so the user is sent to sign in, not to the start. */
  sessionEnded: boolean;
  /** The sign-in code under way, also from before the app was closed. */
  sentCode: SentCode | null;
  setSentCode: (code: SentCode | null) => void;
  consent: ConsentStatus;
  /** Records on the phone that the user accepts the notice and, once signed in, sends it. */
  agree: () => Promise<void>;
  /** Sends a consent that failed to go through once more. */
  retryConsent: () => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthGateContext = createContext<AuthGate | null>(null);

/** Session, consent and what the API refused, as one answer to "which screens may show". */
export function useAuthGate(): AuthGate {
  const gate = use(AuthGateContext);
  if (gate === null) throw new Error('useAuthGate needs an AuthGateProvider above it');
  return gate;
}

export function AuthGateProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const blocks = useSyncExternalStore(appGate.subscribe, appGate.read);

  const { sentCode, setSentCode } = useSentCode();
  const { session, signOut } = useSession((next) => {
    // Nothing of this user may reach the next one: cached rows, a consent, an address or
    // (below) requests.
    void clearPendingConsent().catch(() => undefined);
    setSentCode(null);
    void signOutOfGoogle();
    if (next === 'nobody') {
      queryClient.clear();
    } else {
      // Screens may still be showing the last user's rows: a reset empties them at once.
      queryClient.getMutationCache().clear();
      void queryClient.resetQueries();
    }
  });
  useRereadOnRefresh(queryClient);
  useQueueOwner(session);
  const userId = session.status === 'signedIn' ? session.userId : null;
  // Requests waiting for a consent belong to whoever sent them. Also on sign-in: one that was still
  // on its way at the sign-out may have been refused since.
  useEffect(() => {
    appGate.dropConsent();
    // Not `setSentCode(null)`: the sign-in screen still shows the step it finished on.
    if (userId !== null) forgetStoredCode();
  }, [userId]);
  const { status: consent, sync } = useConsentStatus(userId);
  const phase = gatePhase(
    sentCode === undefined ? { status: 'loading' } : session,
    blocks,
    consent.outcome,
  );

  const gate = useMemo<AuthGate>(
    () => ({
      phase,
      mainOpen:
        phase === 'ready' ||
        (blocks.consentRequired && session.status === 'signedIn' && phase !== 'update'),
      sessionEnded: session.status === 'signedOut' && session.ended,
      sentCode: sentCode ?? null,
      setSentCode,
      consent,
      agree: async () => {
        await savePendingConsent();
        await sync();
      },
      retryConsent: sync,
      signOut,
    }),
    [phase, blocks, session, sentCode, setSentCode, consent, sync, signOut],
  );
  return <AuthGateContext value={gate}>{children}</AuthGateContext>;
}
