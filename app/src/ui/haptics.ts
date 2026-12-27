import { selectionAsync } from 'expo-haptics';

/** The light tick of something picked: a tab, a month, a step of a slider. */
export function tick(): void {
  // A phone without a vibrator has nothing to say about it.
  selectionAsync().catch(() => undefined);
}
