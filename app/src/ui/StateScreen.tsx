import type { ReactElement, ReactNode } from 'react';
import { ScrollView, StyleSheet, View, type RefreshControlProps } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Text } from './primitives/Text';
import { ScreenFooter } from './ScreenFooter';
import { tokens } from './tokens';

export type StateScreenProps = {
  /** The picture above the words. */
  art: ReactNode;
  title: string;
  body: string;
  /** The actions, pinned at the bottom. */
  footer: ReactNode;
  /** More about it, under the message. */
  children?: ReactNode;
  /** Pull to refresh, where there is something to read again. */
  refreshControl?: ReactElement<RefreshControlProps>;
};

/** A screen that is one message: something failed, or something has to be done first. */
export function StateScreen({
  art,
  title,
  body,
  footer,
  children,
  refreshControl,
}: StateScreenProps) {
  const insets = useSafeAreaInsets();
  return (
    <View style={styles.screen}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        testID="screen-scroll"
        refreshControl={refreshControl}
        contentContainerStyle={[styles.content, { paddingTop: insets.top + tokens.space.xl }]}
      >
        <View style={styles.message}>
          {art}
          <Text variant="h1" weight="bold" accessibilityRole="header" style={styles.centred}>
            {title}
          </Text>
          <Text tone="muted" style={styles.centred}>
            {body}
          </Text>
        </View>
        {children}
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: { flexGrow: 1, paddingHorizontal: tokens.space.screen },
  message: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', gap: tokens.space.sm },
  centred: { textAlign: 'center' },
});
