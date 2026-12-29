import { useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  use,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react';

import { savePendingConsent } from '@/features/consent/pendingConsent';
import { useConsentStatus, type ConsentStatus } from '@/features/consent/useConsentStatus';
import { useQueueOwner } from '@/features/upload/useQueueOwner';
import { appGate, type Blocks } from '@/lib/appGate';
import { tokens } from '@/ui/tokens';

import { forgetUser } from './forgetUser';
import { forgetStoredCode, useSentCode, type SentCode } from './useSentCode';
import { typedEmail } from './typedEmail';
import { useRereadOnRefresh } from './useRereadOnRefresh';
import { useSession, type SessionState, type SignOutOptions } from './useSession';

/**
 * Where the user stands:
 * - `starting`: what the phone keeps (the session, a code under way) is being read.
 * - `signedOut`: onboarding.
 * - `checking`: signed in; their consent is being sent or looked up. Whoever was signed in when the
 *   app was opened does not wait for the lookup: they are `ready`, and a late answer moves them on.
 *   A new sign-in stays here for a moment even when nothing is left to check: its screen says so.
 * - `finishing`: signed in with a code, and a password is still to be chosen, for a new account or
 *   instead of a forgotten one. Whoever closes the app here is signed in, and has Settings for it.
 * - `sending`: as `checking`, for a user the app was opened with whose consent is on its way.
 * - `consent`: they have to accept the notice before going on.
 * - `consentFailed`: they accepted it, but the API could not record it.
 * - `ready`: the app is open.
 * - `update`: this version of the app is no longer served.
 */
export type GatePhase =
  | 'starting'
  | 'signedOut'
  | 'finishing'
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
  if (consent === 'checking' || (consent === 'lookup' && !session.restored)) return 'checking';
  const open = consent === 'accepted' || consent === 'lookup';
  return open && !blocks.consentRequired ? 'ready' : 'consent';
}

export type AuthGate = {
  phase: GatePhase;
  /** Someone is signed in, whatever keeps them out of the app. */
  signedIn: boolean;
  /** The app was opened with them signed in: they have not just shown who they are. */
  restored: boolean;
  /** The app's own screens exist: also behind a consent that is asked for once they are open. */
  mainOpen: boolean;
  /** The last session ended by itself, so the user is sent to sign in, not to the start. */
  sessionEnded: boolean;
  /** Signed out because the account was deleted. */
  accountDeleted: boolean;
  /** The sign-in code under way, also from before the app was closed. */
  sentCode: SentCode | null;
  setSentCode: (code: SentCode | null) => void;
  consent: ConsentStatus;
  /** The password is chosen, or put off. */
  finish: () => void;
  /** "You're in" has been seen. */
  greeted: () => void;
  /** Records on the phone that the user accepts the notice and, once signed in, sends it. */
  agree: () => Promise<void>;
  /** Sends a consent that failed to go through once more. */
  retryConsent: () => Promise<void>;
  signOut: (options?: SignOutOptions) => Promise<void>;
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
  /** Who has chosen their password. */
  const [finishedFor, setFinishedFor] = useState<string | null>(null);
  const { session, signOut } = useSession((gone) => {
    // Requests under way are answered below.
    setSentCode(null);
    setFinishedFor(null);
    forgetUser(queryClient, gone);
  });
  useRereadOnRefresh(queryClient);
  useQueueOwner(session);
  const userId = session.status === 'signedIn' ? session.userId : null;
  const newlySignedIn = session.status === 'signedIn' && !session.restored;
  // Requests waiting for a consent belong to whoever sent them. Also on sign-in: one that was still
  // on its way at the sign-out may have been refused since.
  useEffect(() => {
    appGate.dropConsent();
    // Not `setSentCode(null)`: the sign-in screen still shows the step it finished on. A code that
    // was there at the start is for signing in again, to delete the account.
    if (!newlySignedIn) return;
    forgetStoredCode();
    typedEmail.forget();
  }, [userId, newlySignedIn]);
  const { status: consent, sync } = useConsentStatus(userId);
  /** Whose app has been open: its screens then stay, under whatever else the user is asked. */
  const [openFor, setOpenFor] = useState<string | null>(null);
  // Not for whoever signs in again with the app open, to delete the account.
  const enters = newlySignedIn && openFor !== userId;
  const finishing =
    enters &&
    finishedFor !== userId &&
    (sentCode?.for === 'reset' || (sentCode?.for === 'signup' && !session.hasPassword));
  const [greeted, setGreeted] = useState(false);
  useEffect(() => {
    if (!newlySignedIn || finishing) return;
    // The screen says when it is done; this is for when it cannot.
    const timer = setTimeout(() => setGreeted(true), tokens.motion.signedIn.longest);
    return () => {
      clearTimeout(timer);
      setGreeted(false);
    };
  }, [userId, newlySignedIn, finishing]);
  const found = gatePhase(
    sentCode === undefined ? { status: 'loading' } : session,
    blocks,
    consent.outcome,
  );
  const greeting = enters && !greeted;
  const phase =
    finishing && found !== 'update'
      ? 'finishing'
      : found === 'ready' && greeting
        ? 'checking'
        : found;
  const openNow = phase === 'ready' ? userId : openFor === userId ? openFor : null;
  if (openNow !== openFor) setOpenFor(openNow);

  const gate = useMemo<AuthGate>(
    () => ({
      phase,
      signedIn: session.status === 'signedIn',
      restored: session.status === 'signedIn' && session.restored,
      mainOpen: openNow !== null && phase !== 'update',
      sessionEnded: session.status === 'signedOut' && session.ended,
      accountDeleted: session.status === 'signedOut' && session.deleted,
      sentCode: sentCode ?? null,
      setSentCode,
      consent,
      finish: () => setFinishedFor(userId),
      greeted: () => setGreeted(true),
      agree: async () => {
        await savePendingConsent();
        await sync();
      },
      retryConsent: sync,
      signOut,
    }),
    [phase, openNow, userId, session, sentCode, setSentCode, consent, sync, signOut],
  );
  return <AuthGateContext value={gate}>{children}</AuthGateContext>;
}
