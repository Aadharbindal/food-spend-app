import type { PressableStateCallbackType, ViewStyle } from 'react-native';

import { tokens } from '../tokens';

/** For a `Pressable` without a look of its own: it dims at once while a finger is on it. */
export function dimmed({ pressed }: PressableStateCallbackType): ViewStyle {
  return { opacity: pressed ? tokens.color.opacity.pressed : 1 };
}
