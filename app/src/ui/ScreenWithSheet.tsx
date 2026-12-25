import { useState, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { Sheet } from './primitives/Sheet';
import { tokens } from './tokens';

export type ScreenWithSheetProps = {
  /** What the bottom sheet holds; null while it is closed. */
  sheet: ReactNode;
  onCloseSheet: () => void;
  children: ReactNode;
};

/**
 * A screen with one bottom sheet. While that is open, screen readers find nothing else; when it
 * closes, what it held stays drawn while it slides away.
 */
export function ScreenWithSheet({ sheet, onCloseSheet, children }: ScreenWithSheetProps) {
  const open = sheet !== null;
  const [shown, setShown] = useState(sheet);
  if (open && sheet !== shown) setShown(sheet);
  return (
    <View style={styles.fill}>
      <View style={styles.fill} importantForAccessibility={open ? 'no-hide-descendants' : 'auto'}>
        {children}
      </View>
      <Sheet open={open} onClose={onCloseSheet}>
        {open ? sheet : shown}
      </Sheet>
    </View>
  );
}

const styles = StyleSheet.create({ fill: { flex: 1, backgroundColor: tokens.color.ink } });
