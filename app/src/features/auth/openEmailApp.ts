import { startActivityAsync } from 'expo-intent-launcher';

/** Android's FLAG_ACTIVITY_NEW_TASK: the email app opens as itself, not inside Spendish. */
const NEW_TASK = 0x10000000;

/** Opens the phone's email app on its inbox. Rejects when the phone has none. */
export async function openEmailApp(): Promise<void> {
  await startActivityAsync('android.intent.action.MAIN', {
    category: 'android.intent.category.APP_EMAIL',
    flags: NEW_TASK,
  });
}
