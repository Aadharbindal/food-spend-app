import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { tokens } from '@/ui/tokens';

export type SheetActionsProps = {
  leave: { label: string; onPress: () => void };
  go: { label: string; disabled: boolean; onPress: () => void };
};

/** The two ways out of a sheet. */
export function SheetActions({ leave, go }: SheetActionsProps) {
  return (
    <View style={styles.actions}>
      <View style={styles.action}>
        <Button kind="secondary" {...leave} />
      </View>
      <View style={styles.action}>
        <Button kind="primary" {...go} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
  /** Side by side; under each other with large text. */
  action: { flexGrow: 1, flexBasis: tokens.size.dishCard.width },
});
