/** Signing in with a code sent by email or a password (Supabase Auth), and what can go wrong. */
import { isAuthError, isAuthRetryableFetchError } from '@supabase/supabase-js';

import { beginSignIn } from '@/lib/session';
import { supabase } from '@/lib/supabase';

/**
 * `bad_code`: wrong or expired; the service does not say which. `other_account`: not the account
 * that has to sign in again. `account_gone`: that account no longer exists. `no_account`: the address
 * has none. `full`: no new accounts for now. `wrong_password`: or a wrong address; the service does
 * not say which.
 */
export type SignInProblem =
  | 'network'
  | 'bad_code'
  | 'bad_email'
  | 'other_account'
  | 'account_gone'
  | 'no_account'
  | 'full'
  | 'wrong_password'
  | 'weak_password'
  | 'same_password'
  | 'rate_limited'
  | 'unexpected';

const PROBLEM_BY_CODE: Record<string, SignInProblem> = {
  otp_expired: 'bad_code',
  otp_disabled: 'no_account',
  signup_disabled: 'full',
  invalid_credentials: 'wrong_password',
  // Somebody asked for a code for this address and never entered it.
  email_not_confirmed: 'wrong_password',
  weak_password: 'weak_password',
  same_password: 'same_password',
  over_email_send_rate_limit: 'rate_limited',
  over_request_rate_limit: 'rate_limited',
  email_address_invalid: 'bad_email',
  validation_failed: 'bad_email',
};

/** The refusal of our own hook (supabase/migrations, account limit), which comes without a code. */
const LIMIT_REACHED = 'account_limit_reached';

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
    if (isAuthError(error) && error.message === LIMIT_REACHED) return new SignInError('full');
    const code = isAuthError(error) ? error.code : undefined;
    return new SignInError((code !== undefined && PROBLEM_BY_CODE[code]) || 'unexpected');
  }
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

/**
 * What a code is for: a new account, logging in without the password, a forgotten password, a new
 * password for the signed-in user, or that user confirming it is them.
 */
export const CODE_USES = ['signup', 'login', 'reset', 'change', 'confirm'] as const;
export type CodeUse = (typeof CODE_USES)[number];

/** Sends a 6-digit code to the address. Only a sign-up makes an account where there is none. */
export async function sendCode(email: string, use: CodeUse): Promise<void> {
  if (use === 'change' || use === 'confirm') await requireAccount();
  const { error } = await supabase.auth.signInWithOtp({
    email,
    ...(use !== 'signup' && { options: { shouldCreateUser: false } }),
  });
  if (error === null) return;
  const failed = SignInError.from(error);
  // The service has one answer for "no such account" and "no new accounts".
  throw use === 'signup' && failed.problem === 'no_account' ? new SignInError('full') : failed;
}

/** Signs in with the code. The auth gate takes over from the client's own event. */
export async function verifyOtp(email: string, code: string): Promise<void> {
  const send = beginSignIn();
  const { error } = await send(() =>
    supabase.auth.verifyOtp({ email, token: code, type: 'email' }),
  );
  if (error !== null) throw SignInError.from(error);
}

/** Logs in with the password. As with a code, the auth gate takes over from the client's event. */
export async function logInWithPassword(email: string, password: string): Promise<void> {
  const send = beginSignIn();
  const { error } = await send(() => supabase.auth.signInWithPassword({ email, password }));
  if (error !== null) throw SignInError.from(error);
}

/**
 * Gives the signed-in user a new password; the service then ends their sessions on other phones. It
 * takes one only in a session just opened by a code. The mark only says that there is a password.
 */
export async function choosePassword(password: string): Promise<void> {
  const { error } = await supabase.auth.updateUser({ password, data: { password_set: true } });
  if (error !== null) throw SignInError.from(error);
}
