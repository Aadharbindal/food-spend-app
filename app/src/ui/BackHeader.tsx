import { ArrowLeft } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { IconButton } from './primitives/IconButton';
import { tokens } from './tokens';

/** The top of a full-screen step: the way back. */
export function BackHeader({ onBack }: { onBack: () => void }) {
  return (
    <View style={styles.header}>
      <IconButton icon={ArrowLeft} label="Back" onPress={onBack} />
    </View>
  );
}

const styles = StyleSheet.create({
  header: { minHeight: tokens.size.touchTarget, paddingHorizontal: tokens.space.corner },
});
