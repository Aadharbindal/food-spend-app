import { useIsFocused } from 'expo-router';
import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { DeleteForm } from '@/features/orders/DeleteForm';
import { LoadFailed } from '@/features/orders/LoadFailed';
import { describeError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import { leave } from '@/lib/leave';
import { ActionRow } from '@/ui/ActionRow';
import { BackHeader } from '@/ui/BackHeader';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { ScreenWithSheet } from '@/ui/ScreenWithSheet';
import { tokens } from '@/ui/tokens';

import type { AddressState } from './inboundAddressApi';
import { SetUpSteps } from './SetUpSteps';
import { useAddress, useAddressState } from './useOrdersByEmail';

/** Orders by email: making the address, what to do with it in Gmail, and ending it. */
export function OrdersByEmailScreen() {
  const insets = useSafeAreaInsets();
  const query = useAddressState(useIsFocused());
  const { address, make, remove } = useAddress(query.data);
  const [asking, setAsking] = useState<'replace' | 'remove' | null>(null);
  if (query.data === undefined && query.error !== null) {
    return (
      <LoadFailed
        title="Couldn’t load orders by email"
        error={query.error}
        busy={query.isFetching}
        onRetry={() => void query.refetch()}
        other={{ label: 'Back', onPress: leave }}
      />
    );
  }
  const close = () => setAsking(null);
  const write = asking === 'remove' ? remove : make;
  const sheet = asking && (
    <DeleteForm
      {...ASK[asking]}
      write={{ busy: write.isPending, error: write.error }}
      onKeep={close}
      onConfirm={() => write.mutate(undefined, { onSuccess: close })}
    />
  );
  const ask = (what: 'replace' | 'remove') => {
    make.reset();
    remove.reset();
    setAsking(what);
  };
  const state = query.data;
  const made = state?.created_at != null;
  return (
    <ScreenWithSheet sheet={sheet} onCloseSheet={close}>
      <View style={[styles.screen, { paddingTop: insets.top }]}>
        <BackHeader onBack={leave} />
        <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={styles.content}>
          <Text variant="h1" weight="bold" accessibilityRole="header">
            Orders by email
          </Text>
          {state === undefined || address === undefined ? (
            <View accessible accessibilityLabel="Loading" accessibilityState={{ busy: true }}>
              <Skeleton width="100%" height={tokens.size.plates.height} radius="xl" />
            </View>
          ) : (
            <>
              <Words state={state} known={address !== null} />
              {address !== null && state.last_order_at === null && (
                <SetUpSteps address={address} confirmUrl={state.confirm_url} />
              )}
              {made && (
                <View>
                  <ActionRow
                    label="Make a new address"
                    notes={['If somebody else got to know yours']}
                    onPress={() => ask('replace')}
                  />
                  <ActionRow danger label="Stop orders by email" onPress={() => ask('remove')} />
                </View>
              )}
            </>
          )}
        </ScrollView>
        {state?.available === true && !made && (
          <ScreenFooter>
            {make.error !== null && <ProblemText>{describeError(make.error)}</ProblemText>}
            <Button
              kind="primary"
              label="Make my address"
              loading={make.isPending}
              onPress={() => make.mutate()}
            />
          </ScreenFooter>
        )}
      </View>
    </ScreenWithSheet>
  );
}

const ASK = {
  replace: {
    title: 'Make a new address?',
    body: 'The one you have stops working at once. In Gmail you then add the new one and change the filter.',
    label: 'Make a new one',
  },
  remove: {
    title: 'Stop orders by email?',
    body: 'Your address stops working at once. The orders it brought stay. Delete the filter in Gmail too, or Gmail keeps trying.',
    label: 'Stop',
  },
} as const;

/** What the page is for, or how it stands. */
function Words({ state, known }: { state: AddressState; known: boolean }) {
  if (!state.available) {
    return <Text tone="reading">This isn’t available right now. Add your invoices as PDFs.</Text>;
  }
  if (state.last_order_at !== null) {
    return (
      <Text tone="reading" tabular>
        {`It works. The last order email came on ${formatDate(state.last_order_at, 'date')}.`}
      </Text>
    );
  }
  if (state.created_at !== null && !known) {
    return (
      <Text tone="reading">
        Your address can only be shown on the phone it was made on. Set it up there, or make a new
        one here.
      </Text>
    );
  }
  return (
    <View style={styles.words}>
      <Text tone="reading">
        When Swiggy or Toing emails you that an order was delivered, it is added by itself, with its
        bills. You set this up once, in Gmail on a computer.
      </Text>
      <Text variant="small" tone="muted">
        Only those order emails are forwarded. CloudMailin receives them for us; the privacy notice
        says what it keeps.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  content: {
    gap: tokens.space.lg,
    paddingHorizontal: tokens.space.screen,
    paddingBottom: tokens.space.xxl,
  },
  words: { gap: tokens.space.sm },
});
