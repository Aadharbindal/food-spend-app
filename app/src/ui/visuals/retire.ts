import type { SharedValue } from 'react-native-reanimated';

/** Replaced pictures kept alive until the screen is surely done with them. */
const KEPT = 2;

/** Puts away a picture that has just been replaced, and frees the ones put away long enough ago. */
export function retire<T extends { dispose: () => void }>(
  waiting: SharedValue<T[]>,
  replaced: T | null,
): void {
  'worklet';
  const kept = replaced ? [...waiting.get(), replaced] : waiting.get();
  while (kept.length > KEPT) kept.shift()?.dispose();
  waiting.set(kept);
}
