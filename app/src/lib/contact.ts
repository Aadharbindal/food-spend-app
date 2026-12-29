/** How the user reaches us. */
import { Linking } from 'react-native';

import { config } from './config';

/** The contact in the privacy notice. */
export const CONTACT_EMAIL = 'spendish.app01@gmail.com';

/** Opens a new email to us in the phone's email app. Rejects when the phone has none. */
export async function writeToUs(): Promise<void> {
  const subject = encodeURIComponent(`Spendish ${config.appVersion}`);
  await Linking.openURL(`mailto:${CONTACT_EMAIL}?subject=${subject}`);
}
