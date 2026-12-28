import { router } from 'expo-router';
import { ArrowLeft, WifiOff } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAuthGate } from '@/features/auth/AuthGate';
import { config } from '@/lib/config';
import { useOnline } from '@/lib/connection';
import { leave } from '@/lib/leave';
import { NOTICE } from '@/lib/notice';
import { ActionRow } from '@/ui/ActionRow';
import { Banner } from '@/ui/primitives/Banner';
import { IconButton } from '@/ui/primitives/IconButton';
import { Text } from '@/ui/primitives/Text';
import { ScreenWithSheet } from '@/ui/ScreenWithSheet';
import { tokens } from '@/ui/tokens';

import { AccountNumbers } from './AccountNumbers';
import { DeleteAccountSheet } from './DeleteAccountSheet';
import { ExportSheet } from './ExportSheet';
import { passwordTitle } from './PasswordScreen';
import { useAccount, useAccountCounts } from './queries';
import { signedInWith } from './settingsText';
import { useDeleteAccount } from './useDeleteAccount';
import { useExport } from './useExport';

/** Settings (screen 9): the account, the user's rights over their data, and the way out. */
export function SettingsScreen() {
  const insets = useSafeAreaInsets();
  const { signOut } = useAuthGate();
  const online = useOnline();
  const account = useAccount().data ?? null;
  const counts = useAccountCounts();
  const exporting = useExport();
  const deletion = useDeleteAccount(account?.id);

  const sheet =
    exporting.state.at !== 'idle' ? (
      <ExportSheet {...exporting} />
    ) : deletion.state.at !== 'closed' ? (
      <DeleteAccountSheet
        deletion={deletion}
        email={account?.email ?? ''}
        counts={counts.data}
        onExportFirst={() => {
          deletion.close();
          void exporting.start();
        }}
      />
    ) : null;
  const closeSheet = exporting.state.at !== 'idle' ? exporting.close : deletion.close;

  const needsInternet = online ? [] : ['Needs internet'];
  return (
    <ScreenWithSheet sheet={sheet} onCloseSheet={closeSheet}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{
          paddingTop: insets.top + tokens.space.xs,
          paddingBottom: insets.bottom + tokens.space.xxl,
        }}
      >
        <View style={styles.back}>
          <IconButton icon={ArrowLeft} label="Back" onPress={leave} />
        </View>
        <View style={styles.body}>
          {!online && <Banner icon={WifiOff} message="Offline. Some settings need internet." />}
          <View>
            <Text variant="h1" weight="bold" accessibilityRole="header">
              Settings
            </Text>
            {account !== null && (
              <Text tone="muted">
                {[account.email, signedInWith(account.provider)].filter(Boolean).join('\n')}
              </Text>
            )}
          </View>
          <AccountNumbers query={counts} />
          <Group title="Your data">
            <ActionRow label="Privacy notice" onPress={() => router.navigate('/notice')} />
            <ActionRow
              label="Export my data"
              notes={['One file with everything we hold', ...needsInternet]}
              disabled={!online}
              onPress={() => void exporting.start()}
            />
            <ActionRow label="How to get invoices" onPress={() => router.navigate('/guide')} />
          </Group>
          <Group title="Account">
            {account?.email != null && (
              <ActionRow
                label={passwordTitle(account.hasPassword)}
                notes={needsInternet}
                disabled={!online}
                onPress={() => router.navigate('/password')}
              />
            )}
            <ActionRow label="Sign out" onPress={() => void signOut()} />
            <ActionRow
              danger
              label="Delete account"
              notes={['Your orders, invoices and sign-in go for good', ...needsInternet]}
              disabled={!online || account === null}
              onPress={deletion.ask}
            />
          </Group>
          <Group title="About">
            <ActionRow label="Open-source licences" onPress={() => router.navigate('/licences')} />
          </Group>
          <Text variant="small" tone="muted">
            {`Spendish ${config.appVersion} · Privacy notice ${NOTICE.version}`}
          </Text>
        </View>
      </ScrollView>
    </ScreenWithSheet>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View>
      <Text variant="small" weight="semibold" tone="muted" accessibilityRole="header">
        {title}
      </Text>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  back: { paddingHorizontal: tokens.space.corner },
  body: {
    gap: tokens.space.xl,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.sm,
  },
});
