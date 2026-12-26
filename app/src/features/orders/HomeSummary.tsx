import { router } from 'expo-router';
import { useCallback, useMemo } from 'react';
import { StyleSheet, View } from 'react-native';

import { dishCategory } from '@/lib/dishes';
import { formatMoney, formatRupees, toIndiaClock } from '@/lib/format';
import { busiestWeekday, heaviestDay, heavyDayAbove } from '@/lib/orderDays';
import { ALL_MONTHS, monthOf, summarise, type Period, type Summary } from '@/lib/summary';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Money } from '@/ui/primitives/Money';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text, type TextTone } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';
import { DishRail } from '@/ui/visuals/DishRail';
import { Heatmap } from '@/ui/visuals/Heatmap';
import { SpendChart } from '@/ui/visuals/SpendChart';

import { monthChange } from './homeText';
import type { OrderListRow, useDishItems } from './queries';

export type HomeSummaryProps = {
  orders: OrderListRow[];
  dishItems: ReturnType<typeof useDishItems>;
  now: Date;
  /** Every month since the first order, the newest first (`allMonths`). */
  months: Summary['months'];
  /** What the page is about. */
  period: Period;
  /** The month under the finger on the chart: only the total and the change follow it. */
  scrubbed: string | null;
  onScrub: (month: string | null) => void;
};

/** The period's numbers: total, chart, facts, top dishes, order days. */
export function HomeSummary({
  orders,
  dishItems,
  now,
  months,
  period,
  scrubbed,
  onScrub,
}: HomeSummaryProps) {
  const items = dishItems.data;
  const summary = useMemo(
    () => summarise(orders, items ?? [], now, period),
    [orders, items, now, period],
  );
  return (
    <>
      <Spending {...{ summary, months, period, scrubbed, onScrub }} />
      <TopDishes
        dishes={summary.topDishes}
        state={items ? 'ready' : dishItems.isError ? 'failed' : 'loading'}
      />
      {period !== ALL_MONTHS && (
        <OrderDays orders={orders} heat={summary.heat} month={period} now={now} />
      )}
    </>
  );
}

type SpendingProps = Pick<HomeSummaryProps, 'months' | 'period' | 'scrubbed' | 'onScrub'> & {
  summary: Summary;
};

function Spending({ summary, months, period, scrubbed, onScrub }: SpendingProps) {
  const { months: shown, average } = summary;
  const under = shown.find(({ month }) => month === scrubbed);
  const change = monthChange(months, scrubbed ?? period);
  const rest = shown.findIndex(({ month }) => month === period);
  const scrub = useCallback(
    (index: number | null) => onScrub(index === null ? null : (shown[index]?.month ?? null)),
    [onScrub, shown],
  );
  return (
    <View>
      <View style={styles.padded}>
        <Money paise={under?.total ?? summary.total} size="hero" />
        <Text variant="small" weight="medium" tone={change.tone} tabular>
          {change.text}
        </Text>
      </View>
      <SpendChart
        months={shown}
        average={average}
        rest={rest === -1 ? undefined : rest}
        onScrub={scrub}
      />
      <Facts summary={summary} />
    </View>
  );
}

/** They stay with the period while a finger is on the chart. */
function Facts({ summary: { orderCount, feeTotal, total } }: { summary: Summary }) {
  return (
    <View style={[styles.padded, styles.tiles]}>
      <Tile value={String(orderCount)} label={orderCount === 1 ? 'order' : 'orders'} />
      <Tile value={formatRupees(feeTotal)} label="in fees" tone={feeTotal > 0 ? 'red' : 'bone'} />
      <Tile value={orderCount === 0 ? '–' : formatRupees(total / orderCount)} label="an order" />
    </View>
  );
}

function Tile({ value, label, tone = 'bone' }: { value: string; label: string; tone?: TextTone }) {
  return (
    <GlassCard style={styles.tile}>
      <View accessible>
        <Text variant="readingTitle" tone={tone} tabular>
          {value}
        </Text>
        <Text variant="small" tone="muted">
          {label}
        </Text>
      </View>
    </GlassCard>
  );
}

type TopDishesProps = {
  dishes: Summary['topDishes'];
  state: 'loading' | 'failed' | 'ready';
};

function TopDishes({ dishes, state }: TopDishesProps) {
  if (state === 'ready' && dishes.length === 0) return null;
  return (
    <View style={styles.sectionGap}>
      <View style={styles.padded}>
        <SectionTitle>Top dishes</SectionTitle>
      </View>
      {state === 'ready' && (
        <DishRail
          dishes={dishes.map(({ key, name, total }) => ({
            name,
            onPress: () => router.navigate({ pathname: '/dish', params: { dish: key } }),
            totalPaise: total,
            category: dishCategory(name),
          }))}
        />
      )}
      {state === 'loading' && (
        <View style={styles.rail}>
          <Skeleton {...tokens.size.dishCard} radius="xxl" />
          <Skeleton {...tokens.size.dishCard} radius="xxl" />
        </View>
      )}
      {state === 'failed' && (
        <View style={styles.padded}>
          <ProblemText>Your top dishes couldn’t be loaded.</ProblemText>
        </View>
      )}
    </View>
  );
}

function OrderDays({
  orders,
  heat,
  month,
  now,
}: {
  orders: OrderListRow[];
  heat: Summary['heat'];
  month: string;
  now: Date;
}) {
  const heaviest = heaviestDay(heat, month);
  const weekday = busiestWeekday(orders);
  const running = month === monthOf(now.getTime());
  return (
    <View style={styles.section}>
      <SectionTitle>Order days</SectionTitle>
      <Heatmap
        heat={heat}
        heavyAbove={heavyDayAbove(orders, now)}
        month={month}
        // Every day of an earlier month is over.
        today={running ? toIndiaClock(now.getTime()).getUTCDate() : heat.length}
      />
      <View style={styles.facts}>
        {heaviest && (
          <Fact value={formatMoney(heaviest.total)} label={`Heaviest, ${heaviest.name}`} />
        )}
        {weekday && <Fact value={weekday} label="You order most" />}
      </View>
    </View>
  );
}

function Fact({ value, label }: { value: string; label: string }) {
  return (
    <View accessible style={styles.fact}>
      <Text variant="h3" tabular>
        {value}
      </Text>
      <Text variant="small" tone="muted">
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  padded: { paddingHorizontal: tokens.space.screen },
  section: { paddingHorizontal: tokens.space.screen, gap: tokens.space.sm },
  sectionGap: { gap: tokens.space.sm },
  /** Three side by side; with large text they go under each other. */
  tiles: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: tokens.space.xs,
    marginTop: tokens.space.md,
  },
  tile: {
    flexGrow: 1,
    flexBasis: 0,
    minWidth: 'auto',
    paddingHorizontal: tokens.space.sm,
    paddingVertical: tokens.space.sm,
  },
  rail: {
    flexDirection: 'row',
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    overflow: 'hidden',
  },
  facts: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xl },
  fact: { flexGrow: 1 },
});
