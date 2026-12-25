/**
 * Sign in with Google: the phone's account sheet gives an ID token, and Supabase Auth checks it
 * and opens the session. Only where a web client ID is set (config.ts): without one the button is
 * not shown, because it could not work.
 *
 * No nonce: the free google-signin 17 takes none in `configure()` or `signIn()` and its Android
 * code sets none, so the token carries none and `signInWithIdToken` is called without one, as
 * Supabase documents for this library.
 */
import { GoogleSignin } from '@react-native-google-signin/google-signin';

import { config } from '@/lib/config';
import { beginSignIn } from '@/lib/session';
import { supabase } from '@/lib/supabase';

import { requireAccount, SignInError } from './signIn';

export const googleSignInAvailable = config.googleWebClientId !== undefined;

/**
 * `cancelled`: the user closed the sheet, which is not an error. With `onlyAs`, an account with
 * another address is refused before anyone is signed in with it.
 */
export async function signInWithGoogle(onlyAs?: string): Promise<'signed_in' | 'cancelled'> {
  const { googleWebClientId: webClientId } = config;
  if (webClientId === undefined) throw new SignInError('unexpected');
  const send = beginSignIn();
  try {
    await signOutOfGoogle();
    await GoogleSignin.hasPlayServices({ showPlayServicesUpdateDialog: true });
    const response = await GoogleSignin.signIn();
    if (response.type === 'cancelled') return 'cancelled';
    const { idToken, user } = response.data;
    if (idToken === null) throw new SignInError('unexpected');
    if (onlyAs !== undefined) {
      if (user.email.toLowerCase() !== onlyAs.toLowerCase()) {
        throw new SignInError('other_account');
      }
      // Asked last: the service itself would make a new account for an address it does not know.
      await requireAccount();
    }
    const { error } = await send(() =>
      supabase.auth.signInWithIdToken({ provider: 'google', token: idToken }),
    );
    if (error !== null) throw error;
    return 'signed_in';
  } catch (error) {
    throw SignInError.from(error);
  }
}

/**
 * Forgets the chosen Google account, so the next person on this phone picks their own. It never
 * fails: at worst the account is forgotten before the next sheet opens.
 */
export async function signOutOfGoogle(): Promise<void> {
  const { googleWebClientId: webClientId } = config;
  if (webClientId === undefined) return;
  try {
    GoogleSignin.configure({ webClientId });
    await GoogleSignin.signOut();
  } catch {
    // Nothing to tell the user: the app itself is signed out either way.
  }
}
