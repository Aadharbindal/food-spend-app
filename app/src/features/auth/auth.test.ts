import { GoogleSignin } from '@react-native-google-signin/google-signin';
import { AuthApiError, AuthRetryableFetchError } from '@supabase/supabase-js';

import { config } from '@/lib/config';

import { signInWithGoogle, signOutOfGoogle } from './google';
import { sendCodeToAccount, SignInError, signInWithEmailOtp, verifyOtp } from './signIn';
import { fake } from './testing/fakeSupabase';

jest.mock(
  '@/lib/supabase',
  () =>
    jest.requireActual<typeof import('./testing/fakeSupabase')>('./testing/fakeSupabase')
      .supabaseModule,
);
jest.mock('@/lib/config', () => ({
  config: { googleWebClientId: 'web-client.apps.googleusercontent.com' },
}));
jest.mock('@react-native-google-signin/google-signin', () => ({
  GoogleSignin: {
    configure: jest.fn(),
    hasPlayServices: jest.fn(),
    signIn: jest.fn(),
    signOut: jest.fn(),
  },
}));

const google = jest.mocked(GoogleSignin);

function googleReturns(idToken: string | null, email = 'user@example.com'): void {
  google.signIn.mockResolvedValue({
    type: 'success',
    data: { idToken, user: { email } } as never,
  });
}

/** The problem a failed sign-in step reports. */
async function problemOf(step: Promise<unknown>): Promise<string> {
  try {
    await step;
  } catch (error) {
    if (error instanceof SignInError) return error.problem;
    throw error;
  }
  throw new Error('expected a SignInError');
}

beforeEach(() => {
  jest.clearAllMocks();
  fake.reset();
  google.hasPlayServices.mockResolvedValue(true);
});

describe('Google sign-in', () => {
  it('Google sign-in passes the id token to signInWithIdToken', async () => {
    // No nonce: google-signin 17 takes none and its tokens carry none (see google.ts).
    googleReturns('google-id-token');
    await expect(signInWithGoogle()).resolves.toBe('signed_in');
    expect(google.configure).toHaveBeenCalledWith({
      webClientId: 'web-client.apps.googleusercontent.com',
    });
    expect(fake.signInWithIdToken).toHaveBeenCalledWith({
      provider: 'google',
      token: 'google-id-token',
    });
  });

  it('forgets the last account before it opens the sheet, so the chooser always shows', async () => {
    const order: string[] = [];
    google.signOut.mockImplementationOnce(() => {
      order.push('forget');
      return Promise.reject(new Error('no play services'));
    });
    google.signIn.mockImplementationOnce(() => {
      order.push('sheet');
      return Promise.resolve({ type: 'cancelled', data: null });
    });
    await expect(signInWithGoogle()).resolves.toBe('cancelled');
    expect(order).toEqual(['forget', 'sheet']);
  });

  it('signs in again only as the account that was asked for', async () => {
    googleReturns('google-id-token', 'other@example.com');
    expect(await problemOf(signInWithGoogle('user@example.com'))).toBe('other_account');
    expect(fake.signInWithIdToken).not.toHaveBeenCalled();
    fake.restoreSession('user-a');
    googleReturns('google-id-token', 'User@Example.com');
    await expect(signInWithGoogle('user@example.com')).resolves.toBe('signed_in');
  });

  it('never signs in with Google again when the account is gone, or may be', async () => {
    googleReturns('google-id-token');
    fake.accountGone();
    expect(await problemOf(signInWithGoogle('user@example.com'))).toBe('account_gone');
    fake.getUser.mockResolvedValue({
      data: { user: null },
      error: new AuthRetryableFetchError('failed', 0),
    });
    expect(await problemOf(signInWithGoogle('user@example.com'))).toBe('network');
    expect(fake.signInWithIdToken).not.toHaveBeenCalled();
  });

  it('a closed Google sheet is not an error and signs nobody in', async () => {
    google.signIn.mockResolvedValue({ type: 'cancelled', data: null });
    await expect(signInWithGoogle()).resolves.toBe('cancelled');
    expect(fake.signInWithIdToken).not.toHaveBeenCalled();
  });

  it('reports a sheet that failed, a missing token and a refused token', async () => {
    google.signIn.mockRejectedValueOnce(new Error('DEVELOPER_ERROR'));
    expect(await problemOf(signInWithGoogle())).toBe('unexpected');
    googleReturns(null);
    expect(await problemOf(signInWithGoogle())).toBe('unexpected');
    googleReturns('token');
    fake.signInWithIdToken.mockResolvedValue({
      error: new AuthApiError('bad token', 400, 'bad_jwt'),
    });
    expect(await problemOf(signInWithGoogle())).toBe('unexpected');
  });

  it('forgets the Google account on sign-out, and a failure there changes nothing', async () => {
    google.signOut.mockRejectedValue(new Error('no play services'));
    await expect(signOutOfGoogle()).resolves.toBeUndefined();
    expect(google.signOut).toHaveBeenCalledTimes(1);
  });

  it('never touches the Google module without a client id', async () => {
    jest.replaceProperty(config, 'googleWebClientId', undefined);
    await signOutOfGoogle();
    expect(await problemOf(signInWithGoogle())).toBe('unexpected');
    expect(google.configure).not.toHaveBeenCalled();
    expect(google.signOut).not.toHaveBeenCalled();
    jest.restoreAllMocks();
  });
});

describe('the email code', () => {
  it('asks for a code and checks it as an email code', async () => {
    await signInWithEmailOtp('user@example.com');
    expect(fake.signInWithOtp).toHaveBeenCalledWith({ email: 'user@example.com' });
    await verifyOtp('user@example.com', '123456');
    expect(fake.verifyOtp).toHaveBeenCalledWith({
      email: 'user@example.com',
      token: '123456',
      type: 'email',
    });
  });

  it('never makes an account when a user only has to sign in again', async () => {
    fake.accountGone();
    expect(await problemOf(sendCodeToAccount('user@example.com'))).toBe('account_gone');
    expect(fake.signInWithOtp).not.toHaveBeenCalled();
    fake.getUser.mockResolvedValue({ data: { user: { id: 'user-a' } }, error: null });
    await sendCodeToAccount('user@example.com');
    expect(fake.signInWithOtp).toHaveBeenCalledWith({
      email: 'user@example.com',
      options: { shouldCreateUser: false },
    });
    fake.signInWithOtp.mockResolvedValue({ error: new AuthRetryableFetchError('failed', 0) });
    expect(await problemOf(sendCodeToAccount('user@example.com'))).toBe('network');
  });

  it.each([
    [new AuthRetryableFetchError('failed', 0), 'network'],
    [new AuthApiError('expired or invalid', 403, 'otp_expired'), 'bad_code'],
    [new AuthApiError('slow down', 429, 'over_email_send_rate_limit'), 'rate_limited'],
    [new AuthApiError('slow down', 429, 'over_request_rate_limit'), 'rate_limited'],
    [new AuthApiError('no sign-ups', 422, 'otp_disabled'), 'invite_only'],
    [new AuthApiError('no sign-ups', 422, 'signup_disabled'), 'invite_only'],
    [new AuthApiError('bad address', 400, 'email_address_invalid'), 'bad_email'],
    [new AuthApiError('bad address', 400, 'validation_failed'), 'bad_email'],
    // What auth-js makes of a 5xx: the same class as a lost connection, told apart by the status.
    [new AuthRetryableFetchError('server', 500), 'unexpected'],
    [new AuthRetryableFetchError('HTTP 503', 503), 'unexpected'],
  ])('names the problem of %p as %s', async (error, problem) => {
    fake.verifyOtp.mockResolvedValue({ error });
    expect(await problemOf(verifyOtp('user@example.com', '123456'))).toBe(problem);
  });
});
