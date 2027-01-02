import { StyleSheet, View } from 'react-native';

import { alpha, tokens } from '../tokens';
import { Text } from './Text';

/** The number of a step, in a disc; green while it is the one to look at. */
export function StepNumber({ number, current = false }: { number: number; current?: boolean }) {
  return (
    <View style={[styles.number, current && styles.current]}>
      <Text variant="small" weight="bold" tabular tone={current ? 'onEmerald' : 'bone'}>
        {number}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  /** Grows with large text. */
  number: {
    minWidth: tokens.space.xxl,
    minHeight: tokens.space.xxl,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: alpha(tokens.color.white, 0.1),
  },
  current: { backgroundColor: tokens.color.emerald },
});
