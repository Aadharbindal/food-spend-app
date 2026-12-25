import { router } from 'expo-router';

/** Back to where this screen was opened from, or to Home if the app was opened on it. */
export function leave(): void {
  if (router.canGoBack()) router.back();
  else router.replace('/');
}
