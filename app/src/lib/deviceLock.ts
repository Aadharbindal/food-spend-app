/** Asks for what unlocks the phone: a fingerprint, a face, or the PIN. The app never sees it. */
import { authenticateAsync, getEnrolledLevelAsync, SecurityLevel } from 'expo-local-authentication';

/** `none`: the phone has no lock of its own, so there is nothing to ask for. */
export type DeviceLockAnswer = 'passed' | 'refused' | 'none';

let asking: Promise<DeviceLockAnswer> | null = null;

/** One question at a time: a second one gets the first one's answer. */
export function askForDeviceLock(title: string): Promise<DeviceLockAnswer> {
  asking ??= ask(title).finally(() => {
    asking = null;
  });
  return asking;
}

async function ask(promptMessage: string): Promise<DeviceLockAnswer> {
  try {
    if ((await getEnrolledLevelAsync()) === SecurityLevel.NONE) return 'none';
    const { success } = await authenticateAsync({
      promptMessage,
      cancelLabel: 'Not now',
      // A look or a touch is enough: nothing is paid or sent.
      requireConfirmation: false,
    });
    return success ? 'passed' : 'refused';
  } catch {
    return 'refused';
  }
}
