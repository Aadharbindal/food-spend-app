/** Signing in with a code sent by email (Supabase Auth), and what can go wrong with any sign-in. */
import { isAuthError, isAuthRetryableFetchError } from '@supabase/supabase-js';

import { beginSignIn } from '@/lib/session';
import { supabase } from '@/lib/supabase';

/**
 * `bad_code`: wrong or expired; the service does not say which. `other_account`: not the account
 * that has to sign in again. `account_gone`: that account no longer exists. `invite_only`: sign-ups
 * are off, and the address has no account.
 */
export type SignInProblem =
  | 'network'
  | 'bad_code'
  | 'bad_email'
  | 'other_account'
  | 'account_gone'
  | 'invite_only'
  | 'rate_limited'
  | 'unexpected';

const PROBLEM_BY_CODE: Record<string, SignInProblem> = {
  otp_expired: 'bad_code',
  otp_disabled: 'invite_only',
  signup_disabled: 'invite_only',
  over_email_send_rate_limit: 'rate_limited',
  over_request_rate_limit: 'rate_limited',
  email_address_invalid: 'bad_email',
  validation_failed: 'bad_email',
};

/** The one error the sign-in steps throw. It carries no email, code or token. */
export class SignInError extends Error {
  override readonly name = 'SignInError';
  readonly problem: SignInProblem;

  constructor(problem: SignInProblem) {
    super(problem);
    this.problem = problem;
  }

  /** The problem behind anything a sign-in step threw. */
  static from(error: unknown): SignInError {
    if (error instanceof SignInError) return error;
    // The library uses this class for every 5xx too; only without an answer is the status 0.
    if (isAuthRetryableFetchError(error)) {
      return new SignInError(error.status === 0 ? 'network' : 'unexpected');
    }
    const code = isAuthError(error) ? error.code : undefined;
    return new SignInError((code !== undefined && PROBLEM_BY_CODE[code]) || 'unexpected');
  }
}

/** Sends a 6-digit code to the address. A new address gets an account when the code is entered. */
export async function signInWithEmailOtp(email: string): Promise<void> {
  const { error } = await supabase.auth.signInWithOtp({ email });
  if (error !== null) throw SignInError.from(error);
}

/**
 * Whether the signed-in user's account still exists, asked of the sign-in service itself: a session
 * outlives its account for a while. Throws a `SignInError` when there is no clear answer.
 */
export async function accountExists(): Promise<boolean> {
  const { data, error } = await supabase.auth.getUser();
  if (error !== null) {
    if (isAuthError(error) && error.code === 'user_not_found') return false;
    throw SignInError.from(error);
  }
  return data.user !== null;
}

/** For signing in again, which must never make a new account where the old one is gone. */
export async function requireAccount(): Promise<void> {
  if (!(await accountExists())) throw new SignInError('account_gone');
}

/** As above for the signed-in user's own account. */
export async function sendCodeToAccount(email: string): Promise<void> {
  await requireAccount();
  const { error } = await supabase.auth.signInWithOtp({
    email,
    options: { shouldCreateUser: false },
  });
  if (error !== null) throw SignInError.from(error);
}

/** Signs in with the code. The auth gate takes over from the client's own event. */
export async function verifyOtp(email: string, code: string): Promise<void> {
  const send = beginSignIn();
  const { error } = await send(() =>
    supabase.auth.verifyOtp({ email, token: code, type: 'email' }),
  );
  if (error !== null) throw SignInError.from(error);
}
