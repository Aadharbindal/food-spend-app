import { router } from 'expo-router';
import { ChevronRight } from 'lucide-react-native';
import { useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useOrders, type OrderListRow } from '@/features/orders/queries';
import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { formatMonthLong, formatRupees, parseInstant } from '@/lib/format';
import { monthOf } from '@/lib/summary';
import { ActionRow } from '@/ui/ActionRow';
import { Avatar } from '@/ui/primitives/Avatar';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Glow } from '@/ui/primitives/Glow';
import { Icon } from '@/ui/primitives/Icon';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

import { EditNameForm } from './EditNameForm';
import { useProfile } from './useProfile';

const GEAR = require('../../../assets/visuals/gear.webp');

/** Whose account this is, what is in it, and the way to Settings. */
export function AccountScreen() {
  const insets = useSafeAreaInsets();
  const room = useTabRoom();
  const { name, email, initial, keepName } = useProfile();
  const orders = useOrders().data;
  const [editing, setEditing] = useState(false);
  const save = (next: string | null) => {
    setEditing(false);
    void keepName(next);
  };
  return (
    <TabScreen
      tab="account"
      sheet={editing ? <EditNameForm name={name} onSave={save} /> : null}
      onCloseSheet={() => setEditing(false)}
    >
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ paddingTop: insets.top + tokens.space.xl, paddingBottom: room }}
      >
        <Glow />
        <View style={styles.body}>
          <Avatar size="large" initial={initial} />
          <View style={styles.who}>
            <Text variant="h1" weight="bold" accessibilityRole="header" style={styles.centred}>
              {name ?? 'Your account'}
            </Text>
            {email !== null && (
              <Text tone="muted" style={styles.centred}>
                {email}
              </Text>
            )}
          </View>
          <Totals orders={orders} />
          <SettingsCard />
          <View>
            <ActionRow
              label={name === null ? 'Add your name' : 'Edit name'}
              onPress={() => setEditing(true)}
            />
            <ActionRow label="How to get invoices" onPress={() => router.navigate('/guide')} />
          </View>
        </View>
      </ScrollView>
    </TabScreen>
  );
}

/** What the account adds up to; a dash while that is not known, never a zero. */
function Totals({ orders }: { orders: OrderListRow[] | undefined }) {
  const oldest = orders?.at(-1); // Newest first, as they come.
  const spent = orders?.reduce((total, { grand_total }) => total + grand_total, 0);
  const places = orders && new Set(orders.flatMap((order) => order.merchant_name ?? [])).size;
  const since =
    oldest === undefined
      ? 'spent'
      : `since ${formatMonthLong(monthOf(parseInstant(oldest.ordered_at)))}`;
  const facts = [
    [orders?.length, orders?.length === 1 ? 'order' : 'orders'],
    [spent === undefined ? undefined : formatRupees(spent), since],
    [places, places === 1 ? 'restaurant' : 'restaurants'],
  ] as const;
  return (
    <GlassCard style={styles.totals}>
      {facts.map(([value, label], index) => (
        <View key={index} accessible style={[styles.total, index > 0 && styles.divided]}>
          <Text variant="readingTitle" tabular style={styles.centred}>
            {value ?? '–'}
          </Text>
          <Text variant="small" tone="muted" style={styles.centred}>
            {label}
          </Text>
        </View>
      ))}
    </GlassCard>
  );
}

function SettingsCard() {
  return (
    <Pressable
      onPress={() => router.navigate('/settings')}
      accessibilityRole="button"
      accessibilityLabel="Settings"
      style={dimmed}
    >
      <GlassCard style={styles.settings}>
        <Image source={GEAR} style={styles.gear} fadeDuration={0} />
        <View style={styles.settingsText}>
          <Text variant="readingTitle">Settings</Text>
          <Text variant="small" tone="muted">
            Privacy, export and sign out
          </Text>
        </View>
        <Icon icon={ChevronRight} color="muted" />
      </GlassCard>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  body: { gap: tokens.space.lg, paddingHorizontal: tokens.space.screen },
  who: { gap: tokens.space.xxs },
  centred: { textAlign: 'center' },
  /** Side by side; with large text they go under each other. */
  totals: { flexDirection: 'row', flexWrap: 'wrap', paddingVertical: tokens.space.md },
  total: { flexGrow: 1, paddingHorizontal: tokens.space.xs },
  divided: { borderLeftWidth: tokens.size.hairline, borderColor: tokens.color.glassBorder },
  settings: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
  },
  gear: { width: tokens.size.gear, height: tokens.size.gear },
  settingsText: { flex: 1 },
});
