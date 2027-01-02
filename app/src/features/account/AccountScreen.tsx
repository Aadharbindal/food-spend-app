import { router } from 'expo-router';
import { useMemo, useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAddressState } from '@/features/byEmail/useOrdersByEmail';
import { useDishItems, useOrders } from '@/features/orders/queries';
import { useAccount } from '@/features/settings/queries';
import { exportProblem, signedInWith } from '@/features/settings/settingsText';
import { TabScreen, useTabRoom } from '@/features/tabs/TabScreen';
import { useOnline } from '@/lib/connection';
import { CONTACT_EMAIL, writeToUs } from '@/lib/contact';
import { useNow } from '@/lib/foreground';
import { formatCount, parseInstant } from '@/lib/format';
import { useSampleMode } from '@/lib/sampleMode';
import { pdfKept } from '@/lib/sourceInvoice';
import { ALL_MONTHS, monthOf } from '@/lib/summary';
import { ActionRow } from '@/ui/ActionRow';
import { Glow } from '@/ui/primitives/Glow';
import { Pill } from '@/ui/primitives/Pill';
import { dimmed } from '@/ui/primitives/pressed';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { RowGroup } from '@/ui/RowGroup';
import { tokens } from '@/ui/tokens';

import { AccountCard } from './AccountCard';
import { cardFacts } from './cardFacts';
import { EditNameForm } from './EditNameForm';
import { monthFacts, orderedMonths } from './monthFacts';
import { MonthOffer } from './MonthOffer';
import { shareOrdersFile } from './ordersFile';
import { ReminderForm } from './ReminderForm';
import { ThisPhone } from './ThisPhone';
import { usePhoneSettings } from './usePhoneSettings';
import { useProfile } from './useProfile';
import { useMayNotify } from './useReminder';
import { useSharing } from './useSharing';

const GEAR = require('../../../assets/visuals/gear.webp');

/** Whose account this is, what can be done with its orders, and how the app behaves on this phone. */
export function AccountScreen() {
  const insets = useSafeAreaInsets();
  const room = useTabRoom();
  const { name, email, keepName } = useProfile();
  const account = useAccount().data ?? null;
  const orders = useOrders().data;
  const items = useDishItems().data;
  const sample = useSampleMode();
  const now = useNow();
  const { settings, unreadable, readAgain, change } = usePhoneSettings();
  const { allowed, ask } = useMayNotify();
  const [sheet, setSheet] = useState<'name' | 'reminder' | null>(null);
  const close = () => setSheet(null);

  const facts = useMemo(() => cardFacts(orders, items), [orders, items]);
  const latest = useMemo(() => {
    const month = orders && orderedMonths(orders, new Date(now))[0]?.month;
    return month === undefined ? null : monthFacts(orders ?? [], items ?? [], month);
  }, [orders, items, now]);
  const oldest = orders?.at(-1); // Newest first, as they come.

  return (
    <TabScreen
      tab="account"
      sheet={
        sheet === 'name' ? (
          <EditNameForm
            name={name}
            onSave={(next) => {
              close();
              void keepName(next);
            }}
          />
        ) : sheet === 'reminder' ? (
          <ReminderForm
            reminder={settings?.reminder ?? null}
            amounts={settings?.reminderAmounts ?? false}
            ask={ask}
            onSave={(reminder, reminderAmounts) => change({ reminder, reminderAmounts })}
            onClose={close}
          />
        ) : null
      }
      onCloseSheet={close}
    >
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ paddingTop: insets.top + tokens.space.sm, paddingBottom: room }}
      >
        <Glow />
        <View style={styles.body}>
          <View style={styles.header}>
            <Text variant="h1" weight="bold" accessibilityRole="header">
              Account
            </Text>
            <Pressable
              onPress={() => router.navigate('/settings')}
              accessibilityRole="button"
              accessibilityLabel="Settings"
              hitSlop={(tokens.size.touchTarget - gear.button) / 2}
              style={(state) => [styles.settings, dimmed(state)]}
            >
              <Image source={GEAR} style={styles.gear} fadeDuration={0} />
            </Pressable>
          </View>
          <AccountCard
            name={name}
            since={account?.createdAt == null ? null : monthOf(account.createdAt)}
            firstOrder={oldest === undefined ? null : monthOf(parseInstant(oldest.ordered_at))}
            facts={facts}
            sample={sample}
          />
          <View style={styles.who}>
            <View style={styles.email}>
              {email !== null && <Text numberOfLines={1}>{email}</Text>}
              {account !== null && (
                <Text variant="small" tone="muted">
                  {signedInWith(account.provider)}
                </Text>
              )}
            </View>
            <Pill
              label={name === null ? 'Add your name' : 'Edit name'}
              onPress={() => setSheet('name')}
            />
          </View>
          {latest !== null && !sample && (
            <MonthOffer month={latest.month} dish={latest.dish?.name ?? null} />
          )}
          <YourOrders
            orders={orders?.length}
            pdfs={orders?.filter((order) => pdfKept(order.source_invoices, new Date(now))).length}
            sample={sample}
            visit={now}
          />
          {settings && (
            <ThisPhone
              settings={settings}
              change={change}
              mayNotify={allowed}
              onReminder={() => setSheet('reminder')}
            />
          )}
          {unreadable && (
            <RowGroup title="This phone">
              <ActionRow
                label="Couldn’t read the settings"
                notes={['Tap to try again. Until then amounts stay hidden.']}
                onPress={readAgain}
              />
            </RowGroup>
          )}
          <Help />
        </View>
      </ScrollView>
    </TabScreen>
  );
}

type YourOrdersProps = {
  /** How many there are, and of how many the PDF can still be opened; undefined: not known. */
  orders: number | undefined;
  pdfs: number | undefined;
  sample: boolean;
  /** Opens the Orders page afresh. */
  visit: number;
};

const SAMPLE = 'Not for the sample orders';

function YourOrders({ orders, pdfs, sample, visit }: YourOrdersProps) {
  const online = useOnline();
  const { busy, error, start } = useSharing(shareOrdersFile);
  const byEmail = useAddressState().data;
  const none = orders === 0;
  return (
    <RowGroup title="Your orders">
      <ActionRow
        label="Invoice PDFs"
        notes={[
          sample
            ? SAMPLE
            : pdfs
              ? `${formatCount(pdfs, 'PDF')} still here to open`
              : 'Each one can be opened for 30 days',
        ]}
        disabled={sample || !pdfs}
        onPress={() =>
          router.navigate({
            pathname: '/orders',
            params: { month: ALL_MONTHS, pdf: '1', visit: String(visit) },
          })
        }
      />
      <ActionRow
        label="Orders for Excel"
        notes={[
          sample
            ? SAMPLE
            : none
              ? 'Once you have added an invoice'
              : busy
                ? 'Preparing the file…'
                : 'Every dish, fee and tax on a line of its own',
          ...(online ? [] : ['Needs internet']),
        ]}
        disabled={sample || none || !online}
        busy={busy}
        onPress={() => void start()}
      />
      {error !== null && <ProblemText>{exportProblem(error)}</ProblemText>}
      {byEmail?.available === true && (
        <ActionRow
          label="Orders by email"
          notes={[
            byEmail.created_at === null
              ? 'New Swiggy and Toing orders add themselves'
              : byEmail.last_order_at === null
                ? 'Finish setting it up in Gmail'
                : 'On',
          ]}
          onPress={() => router.navigate('/by-email')}
        />
      )}
      <ActionRow label="How to get invoices" onPress={() => router.navigate('/guide')} />
    </RowGroup>
  );
}

function Help() {
  const [noEmailApp, setNoEmailApp] = useState(false);
  return (
    <RowGroup title="Help">
      <ActionRow
        label="Write to us"
        notes={['When something is wrong or missing in the app']}
        onPress={() =>
          void writeToUs().then(
            () => setNoEmailApp(false),
            () => setNoEmailApp(true),
          )
        }
      />
      {noEmailApp && <ProblemText>{`No email app opened. Write to ${CONTACT_EMAIL}.`}</ProblemText>}
    </RowGroup>
  );
}

const { gear } = tokens.size;
const styles = StyleSheet.create({
  body: { gap: tokens.space.lg, paddingHorizontal: tokens.space.screen },
  /** Its card is close under it, closer than the parts of the page to each other. */
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: tokens.space.sm - tokens.space.lg,
  },
  settings: {
    width: gear.button,
    height: gear.button,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: tokens.radius.pill,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.glassFrom,
  },
  gear: { width: gear.icon, height: gear.icon },
  who: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.md },
  email: { flex: 1 },
});
