import { UtensilsCrossed } from 'lucide-react-native';
import { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dishCategory } from '@/lib/dishes';
import { dishStats, type DishPlace, type DishStats } from '@/lib/dishStats';
import { useNow } from '@/lib/foreground';
import {
  formatCount,
  formatMoney,
  formatMonthLong,
  formatRupees,
  parseInstant,
} from '@/lib/format';
import { leave } from '@/lib/leave';
import { monthOf } from '@/lib/summary';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Icon } from '@/ui/primitives/Icon';
import { Money } from '@/ui/primitives/Money';
import { Text, type TextTone } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';
import { SpendChart } from '@/ui/visuals/SpendChart';

import { LoadFailed } from './LoadFailed';
import { HeadingLoading } from './OrderHeader';
import { dateOf, restaurantName } from './orderText';
import { PhotoHeader } from './PhotoHeader';
import { useDishItems, useOrders } from './queries';
import { StaleBanner } from './StaleBanner';
import { usePullToRefresh } from './usePullToRefresh';

/** One dish over all orders. `dish` is its `dishKey`. */
export function DishScreen({ dish }: { dish: string }) {
  const insets = useSafeAreaInsets();
  const orders = useOrders();
  const items = useDishItems();
  const readAgain = () => Promise.all([orders.refetch(), items.refetch()]);
  const pull = usePullToRefresh(readAgain);
  const now = useNow();
  const stats = useMemo(
    () =>
      orders.data && items.data
        ? dishStats(orders.data, items.data, dish, new Date(now))
        : undefined,
    [orders.data, items.data, dish, now],
  );

  if (stats === null) return <DishGone />;
  const failed = [orders, items].find((query) => query.data === undefined && query.isError);
  if (failed?.error) {
    return (
      <LoadFailed
        title="Couldn’t load the dish"
        error={failed.error}
        busy={orders.isFetching || items.isFetching}
        onRetry={() => void readAgain()}
        other={{ label: 'Back', onPress: leave }}
      />
    );
  }
  return (
    <View style={styles.screen}>
      <ScrollView
        showsVerticalScrollIndicator={false}
        refreshControl={pull}
        contentContainerStyle={{ paddingBottom: insets.bottom + tokens.space.xxl }}
      >
        <PhotoHeader category={dishCategory(stats?.name ?? dish)}>
          {stats ? <Heading {...stats} /> : <HeadingLoading />}
        </PhotoHeader>
        {stats && (
          <View style={styles.sections}>
            <View style={styles.padded}>
              <StaleBanner query={items} />
              {stats.yearlySaving !== null && <Saving paise={stats.yearlySaving} />}
            </View>
            <Prices {...stats} />
            <Places places={stats.places} />
          </View>
        )}
      </ScrollView>
    </View>
  );
}

function Heading({ name, times, first, last, total }: DishStats) {
  const since = formatMonthLong(monthOf(parseInstant(first)));
  return (
    <>
      <Text variant="h1" accessibilityRole="header">
        {name}
      </Text>
      <Text variant="small" tone="reading">
        {times === 1
          ? `Once, on ${dateOf(first)}`
          : `${times} times since ${since} · last on ${dateOf(last)}`}
      </Text>
      <Money paise={total} size="hero" style={styles.total} />
    </>
  );
}

function Saving({ paise }: { paise: number }) {
  return (
    <GlassCard tone="saving" style={styles.saving}>
      <View accessible>
        <Text variant="small" tone="reading">
          Order it one time less a month
        </Text>
        <Text variant="h2" tone="emerald" tabular>
          {formatRupees(paise)} saved in a year
        </Text>
      </View>
    </GlassCard>
  );
}

function Prices({ prices, variant }: DishStats) {
  const [scrubbed, setScrubbed] = useState<number | null>(null);
  const first = prices[0];
  const shown = prices[scrubbed ?? prices.length - 1];
  if (first === undefined || shown === undefined) return null;
  const change = priceChange(first, shown);
  // A flat line would say no more than the words do.
  const moved = prices.some(({ price }) => price !== first.price);
  return (
    <View>
      <View style={[styles.padded, styles.price]}>
        <SectionTitle>Price of a plate</SectionTitle>
        <View style={styles.priceRow}>
          <Text variant="h3" tabular>
            {formatMoney(shown.price)} in {formatMonthLong(shown.month)}
            {variant === null ? '' : ` · ${variant}`}
          </Text>
          {prices.length > 1 && (
            <Text variant="small" weight="semibold" tone={change.tone} tabular>
              {change.text}
            </Text>
          )}
        </View>
      </View>
      {moved && (
        <SpendChart
          small
          label="Price of a plate by month"
          months={prices.map(({ month, price }) => ({ month, total: price }))}
          average={null}
          onScrub={setScrubbed}
        />
      )}
    </View>
  );
}

type MonthPrice = DishStats['prices'][number];

function priceChange(first: MonthPrice, shown: MonthPrice): { text: string; tone: TextTone } {
  const change = shown.price - first.price;
  if (change === 0) {
    return { text: `Unchanged since ${formatMonthLong(first.month)}`, tone: 'muted' };
  }
  const amount = formatMoney(Math.abs(change));
  return change > 0
    ? { text: `${amount} up`, tone: 'red' }
    : { text: `${amount} down`, tone: 'emerald' };
}

function Places({ places }: { places: DishPlace[] }) {
  // Side by side, large text leaves a name no room: the amount goes under it.
  const stacked = useWindowDimensions().fontScale >= tokens.font.stackFrom;
  return (
    <View style={styles.padded}>
      <SectionTitle>Where from</SectionTitle>
      {places.map(({ name, total, times }) => (
        <View key={name ?? ''} accessible style={[styles.place, !stacked && styles.beside]}>
          <View style={!stacked && styles.placeName}>
            <Text variant="h3" numberOfLines={stacked ? 2 : 1}>
              {restaurantName(name)}
            </Text>
            <Text variant="small" tone="muted">
              {formatCount(times, 'time')}
            </Text>
          </View>
          <View style={!stacked && styles.amount}>
            <Money paise={total} size="md" />
            {times > 1 && (
              <Text variant="small" tone="muted" tabular>
                {formatRupees(total / times)} on average
              </Text>
            )}
          </View>
        </View>
      ))}
    </View>
  );
}

/** Deleted or corrected meanwhile, or a link that names no dish. */
function DishGone() {
  return (
    <StateScreen
      art={<Icon icon={UtensilsCrossed} size="hero" color="muted" />}
      title="This dish is no longer here"
      body="None of your orders has it now."
      footer={<Button kind="primary" label="Back" onPress={leave} />}
    />
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  sections: { gap: tokens.space.xxl, paddingTop: tokens.space.lg },
  padded: { paddingHorizontal: tokens.space.screen },
  total: { marginTop: tokens.space.sm },
  saving: { padding: tokens.space.md },
  price: { gap: tokens.space.xxs },
  priceRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    columnGap: tokens.space.sm,
  },
  place: { paddingVertical: tokens.space.sm },
  beside: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.sm },
  placeName: { flex: 1 },
  amount: { alignItems: 'flex-end' },
});
