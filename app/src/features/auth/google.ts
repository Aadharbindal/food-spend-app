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
import { supabase } from '@/lib/supabase';

import { SignInError } from './signIn';

export const googleSignInAvailable = config.googleWebClientId !== undefined;

/** `cancelled`: the user closed the sheet, which is not an error. */
export async function signInWithGoogle(): Promise<'signed_in' | 'cancelled'> {
  const { googleWebClientId: webClientId } = config;
  if (webClientId === undefined) throw new SignInError('unexpected');
  try {
    await signOutOfGoogle();
    await GoogleSignin.hasPlayServices({ showPlayServicesUpdateDialog: true });
    const response = await GoogleSignin.signIn();
    if (response.type === 'cancelled') return 'cancelled';
    if (response.data.idToken === null) throw new SignInError('unexpected');
    const { error } = await supabase.auth.signInWithIdToken({
      provider: 'google',
      token: response.data.idToken,
    });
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
