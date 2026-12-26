import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ScreenWithSheet } from '@/ui/ScreenWithSheet';
import { tokens } from '@/ui/tokens';

import { TabBar, type Tab } from './TabBar';

const { tabBar } = tokens.size;

/** How much a tab's page leaves free at its end, so that the menu covers nothing of it. */
export function useTabRoom(): number {
  const { bottom } = useSafeAreaInsets();
  return bottom + tabBar.gap + tabBar.height + tabBar.lift + tokens.space.md;
}

export type TabScreenProps = {
  tab: Tab;
  /** What the bottom sheet holds; null while it is closed. It covers the menu too. */
  sheet?: ReactNode;
  onCloseSheet?: () => void;
  docked?: boolean;
  children: ReactNode;
};

/** One tab's page with the menu. */
export function TabScreen({
  tab,
  sheet = null,
  onCloseSheet = NOTHING,
  docked = false,
  children,
}: TabScreenProps) {
  return (
    <ScreenWithSheet sheet={sheet} onCloseSheet={onCloseSheet}>
      <View style={styles.page}>{children}</View>
      <TabBar tab={tab} docked={docked} />
    </ScreenWithSheet>
  );
}

const NOTHING = () => undefined;
const styles = StyleSheet.create({ page: { flex: 1 } });
