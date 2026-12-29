import { Tabs } from 'expo-router/js-tabs';
import { StyleSheet, View } from 'react-native';

import { NameScreen } from '@/features/account/NameScreen';
import { useProfile } from '@/features/account/useProfile';
import { rewrittenScreens } from '@/ui/rewritten';
import { tokens } from '@/ui/tokens';

/** The four tabs. Before them, once, the user is asked for a name. */
export default function TabsLayout() {
  const { state } = useProfile();
  // Read from the phone, so over in a moment.
  if (state === 'reading') return <View style={styles.blank} />;
  if (state === 'toAsk') return <NameScreen />;
  // Each screen draws the menu itself, so that its sheets cover it (TabScreen).
  return (
    <Tabs screenOptions={OPTIONS} tabBar={NO_BAR} screenLayout={screenLayout}>
      <Tabs.Screen name="index" />
      <Tabs.Screen name="orders" />
      <Tabs.Screen name="insights" />
      <Tabs.Screen name="account" />
    </Tabs>
  );
}

// The setting is on Account, which must not jump back to its top.
const screenLayout = rewrittenScreens('account');
const NO_BAR = () => null;
const OPTIONS = { headerShown: false, sceneStyle: { backgroundColor: tokens.color.ink } } as const;
const styles = StyleSheet.create({ blank: { flex: 1, backgroundColor: tokens.color.ink } });
