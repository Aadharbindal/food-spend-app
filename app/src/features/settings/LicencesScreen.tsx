import { FlashList } from '@shopify/flash-list';
import { router, useLocalSearchParams } from 'expo-router';
import { ArrowLeft } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { leave } from '@/lib/leave';
import { packages, texts } from '@/lib/licences.json';
import { ActionRow } from '@/ui/ActionRow';
import { IconButton } from '@/ui/primitives/IconButton';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

type Package = (typeof packages)[number];

/** Names a package in the address: some are in the app in two versions. */
const keyOf = ({ name, version }: Package) => `${name}@${version}`;
const about = ({ version, licence }: Package) => [version, licence].filter(Boolean).join(' · ');

/** The open-source software in the app: the list, or with `of` the licence of one. */
export function LicencesScreen() {
  const { of } = useLocalSearchParams<{ of?: string }>();
  const opened = packages.find((item) => keyOf(item) === of);
  return opened ? <LicenceText item={opened} /> : <LicenceList />;
}

function LicenceList() {
  const insets = useSafeAreaInsets();
  return (
    <Page>
      <FlashList
        showsVerticalScrollIndicator={false}
        data={packages}
        keyExtractor={keyOf}
        renderItem={({ item }) => (
          <ActionRow
            label={item.name}
            notes={[about(item)]}
            onPress={() => router.push({ pathname: '/licences', params: { of: keyOf(item) } })}
          />
        )}
        ListHeaderComponent={
          <View style={styles.head}>
            <Text variant="h1" weight="bold" accessibilityRole="header">
              Open-source licences
            </Text>
            <Text tone="muted">
              Spendish is built with this software. Thank you to its authors.
            </Text>
          </View>
        }
        contentContainerStyle={{ ...inset, paddingBottom: insets.bottom + tokens.space.xxl }}
      />
    </Page>
  );
}

function LicenceText({ item }: { item: Package }) {
  const insets = useSafeAreaInsets();
  return (
    <Page>
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ ...inset, paddingBottom: insets.bottom + tokens.space.xxl }}
      >
        <View style={styles.head}>
          <Text variant="h1" weight="bold" accessibilityRole="header">
            {item.name}
          </Text>
          <Text tone="muted">{about(item)}</Text>
        </View>
        <Text variant="small" tone="reading" selectable>
          {texts[item.text]}
        </Text>
      </ScrollView>
    </Page>
  );
}

function Page({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.page, { paddingTop: insets.top + tokens.space.xs }]}>
      <View style={styles.back}>
        <IconButton icon={ArrowLeft} label="Back" onPress={leave} />
      </View>
      {children}
    </View>
  );
}

const inset = { paddingHorizontal: tokens.space.screen };

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: tokens.color.ink },
  back: { paddingHorizontal: tokens.space.corner },
  head: { gap: tokens.space.xs, paddingTop: tokens.space.sm, paddingBottom: tokens.space.lg },
});
