/**
 * Ending the session on this phone, and who is signed in while that is under way. The Supabase
 * client first waits for a token refresh in progress, up to half a minute without a connection, and
 * only then removes the session: whichever session is there by then.
 */
import { forgetStoredSession, storedUserId, supabase } from './supabase';
import { within } from './timeout';

/** How long the client may take before the session is taken off the phone for it. */
const SIGN_OUT_LIMIT_MS = 2_000;

/** The sign-out under way: whose, and when the client is done with it. */
let leaving: { userId: string; done: Promise<void> } | null = null;
/** How often somebody has signed out: a sign-in begun before the last time is called off. */
let signOuts = 0;
/** The sign-in requests on their way; `over` never fails. */
const entering = new Set<{ since: number; over: Promise<unknown> }>();

/**
 * The user of the session on this phone, or null. From the moment they press "Sign out" they no
 * longer count, however long the client takes.
 */
export async function signedInUserId(): Promise<string | null> {
  const gone = leaving?.userId;
  const userId = await storedUserId();
  return userId === gone || userId === leaving?.userId ? null : userId;
}

/** Signs the user out of this phone; done after 2 s at the latest, with or without a connection. */
export async function endSession(userId: string): Promise<void> {
  signOuts += 1;
  const calledOff = [...entering].map(({ over }) => over);
  const done = leaveClient()
    .then(async () => {
      if (calledOff.length === 0) return;
      // A sign-in cannot be taken back, so the session it may still open is ended too.
      await Promise.all(calledOff);
      await leaveClient();
    })
    .then(() => forgetSessionOf(userId));
  const mine = { userId, done };
  leaving = mine;
  void done.then(() => {
    if (leaving === mine) leaving = null;
  });
  // The app may be closed before the client is done, and the session must not be there on the
  // next start.
  const late = await within(
    done.then(() => false),
    SIGN_OUT_LIMIT_MS,
    true,
  );
  if (late) await forgetSessionOf(userId);
}

/** `local`: this phone only. The client also revokes the session at the service. */
async function leaveClient(): Promise<void> {
  await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined);
}

/**
 * Begins a sign-in, and returns how to send its request. That waits for a sign-out under way, which
 * would remove the new session. A sign-out after the beginning calls the sign-in off: its request
 * is not sent any more, or its session does not count (`signInCalledOff`), and it fails.
 */
export function beginSignIn(): <T>(request: () => Promise<T>) => Promise<T> {
  const since = signOuts;
  const checkWanted = () => {
    if (since !== signOuts) throw new Error('signed out meanwhile');
  };
  return async (request) => {
    await leaving?.done;
    checkWanted();
    const answer = request();
    const attempt = { since, over: answer.catch(() => undefined) };
    entering.add(attempt);
    try {
      const result = await answer;
      checkWanted();
      return result;
    } finally {
      entering.delete(attempt);
    }
  };
}

/**
 * Whether a session that opens now is of a sign-in that was called off. None that still counts can
 * be on its way then: it waits for the sign-out, which waits for those called off.
 */
export function signInCalledOff(): boolean {
  return [...entering].some(({ since }) => since !== signOuts);
}

async function forgetSessionOf(userId: string): Promise<void> {
  try {
    if ((await storedUserId()) === userId) await forgetStoredSession();
  } catch {
    // The storage cannot be read now, so nor can the session.
  }
}
