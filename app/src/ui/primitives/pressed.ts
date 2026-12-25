import type { PressableStateCallbackType, ViewStyle } from 'react-native';

/** For a `Pressable` without a look of its own: it dims at once while a finger is on it. */
export function dimmed({ pressed }: PressableStateCallbackType): ViewStyle {
  return { opacity: pressed ? 0.6 : 1 };
}
