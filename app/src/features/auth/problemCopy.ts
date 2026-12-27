import type { SignInProblem } from './signIn';

/** What the sign-in screens say about a problem (docs/design/m3/v3-states.html). */
export const EMAIL_PROBLEM: Record<SignInProblem, string> = {
  network: 'Offline. Connect to sign in.',
  bad_email: 'That email address doesn’t look right. Check it and try again.',
  bad_code: 'That code didn’t work. Check it, or get a new one.',
  other_account: 'That’s a different account. Choose the one you use here.',
  account_gone: 'This account no longer exists.',
  invite_only: 'Spendish is invite only for now. Use the email address you were invited with.',
  rate_limited: 'Too many tries for now. Wait a few minutes, then try again.',
  unexpected: 'Something went wrong. Try again in a moment.',
};

export const EXPIRED_CODE = 'That code has expired. Get a new one.';

/** How long a code works: `otp_expiry` in supabase/config.jsonc, and Supabase's own default. */
export const CODE_LIFETIME_MS = 60 * 60 * 1000;

/** Supabase sends one address at most one code a minute. */
export const RESEND_AFTER_MS = 60_000;

/** The service answers a wrong and an expired code alike, so the age of the code tells them apart. */
export function codeProblemCopy(problem: SignInProblem, codeAgeMs: number): string {
  return problem === 'bad_code' && codeAgeMs >= CODE_LIFETIME_MS
    ? EXPIRED_CODE
    : EMAIL_PROBLEM[problem];
}
