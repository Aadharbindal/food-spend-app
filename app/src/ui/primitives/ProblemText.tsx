import { CircleAlert } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { Icon } from './Icon';
import { Text } from './Text';

/** What went wrong, next to where it happened. Screen readers hear it when it appears. */
export function ProblemText({ children }: { children: string }) {
  return (
    <View
      accessible
      accessibilityRole="alert"
      accessibilityLiveRegion="assertive"
      accessibilityLabel={children}
      style={styles.row}
    >
      <Icon icon={CircleAlert} size="small" color="red" />
      <Text variant="small" tone="redOnTint" style={styles.text}>
        {children}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.xs,
  },
  text: { flex: 1 },
});
