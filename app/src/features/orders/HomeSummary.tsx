import { router } from 'expo-router';
import { useCallback, useMemo, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { dishCategory } from '@/lib/dishes';
import { budgetRecord } from '@/lib/budget';
import { formatCount, formatMoney, formatRupees, toIndiaClock } from '@/lib/format';
import { busiestWeekday, heaviestDay, heavyDayAbove } from '@/lib/orderDays';
import {
  ALL_MONTHS,
  allMonths,
  monthOf,
  summarise,
  type Period,
  type Summary,
} from '@/lib/summary';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { StatTile, statTiles } from '@/ui/StatTile';
import { tokens } from '@/ui/tokens';
import { DishRail } from '@/ui/visuals/DishRail';
import { Heatmap } from '@/ui/visuals/Heatmap';
import { SpendPlates } from '@/ui/visuals/SpendPlates';

import { monthChange } from './homeText';
import { MonthPlate } from './MonthPlate';
import type { OrderListRow, useDishItems } from './queries';
import { TipCard } from './TipCard';
import type { Budget } from './useBudget';

export type HomeSummaryProps = {
  orders: OrderListRow[];
  dishItems: ReturnType<typeof useDishItems>;
  now: Date;
  /** What the page is about. */
  period: Period;
  /** The month under the finger on the chart: only the plate and the change follow it. */
  scrubbed: string | null;
  onScrub: (month: string | null) => void;
  onPick: (month: string) => void;
  /** What a month may cost, and what it usually does. */
  budget: Budget['budget'];
  usual: number | null;
  onBudget: (() => void) | undefined;
  /** The orders themselves. */
  children: ReactNode;
};

/** The period on its plate, its facts, a tip, the dishes, the months, the orders and their days. */
export function HomeSummary(props: HomeSummaryProps) {
  const { orders, dishItems, now, period, scrubbed, budget, usual, onBudget, children } = props;
  const items = dishItems.data;
  const summary = useMemo(
    () => summarise(orders, items ?? [], now, period),
    [orders, items, now, period],
  );
  const under = summary.months.find(({ month }) => month === scrubbed);
  return (
    <>
      <View>
        <MonthPlate
          {...{ orders, now, budget, usual, onBudget }}
          period={scrubbed ?? period}
          total={under?.total ?? summary.total}
        />
        <View style={[styles.padded, styles.cards]}>
          <Facts summary={summary} />
          {items && <TipCard orders={orders} items={items} now={now} />}
        </View>
      </View>
      <TopDishes
        dishes={summary.topDishes}
        state={items ? 'ready' : dishItems.isError ? 'failed' : 'loading'}
      />
      <Months {...props} summary={summary} />
      {children}
      {period !== ALL_MONTHS && (
        <OrderDays orders={orders} heat={summary.heat} month={period} now={now} />
      )}
    </>
  );
}

type MonthsProps = Pick<
  HomeSummaryProps,
  'orders' | 'now' | 'period' | 'scrubbed' | 'onScrub' | 'onPick' | 'budget'
> & {
  summary: Summary;
};

/** Six months as stacks of plates, how the one picked compares with the one before, and the budget. */
function Months(props: MonthsProps) {
  const { orders, now, summary, period, scrubbed, onScrub, onPick, budget } = props;
  const { months: shown, average } = summary;
  const record = useMemo(() => {
    const first = allMonths(orders, now).at(-1)?.month;
    return budget == null || first === undefined ? null : budgetRecord(shown, first, now, budget);
  }, [orders, now, shown, budget]);
  const change = useMemo(
    () => monthChange(orders, now, scrubbed ?? period),
    [orders, now, scrubbed, period],
  );
  const picked = shown.findIndex(({ month }) => month === period);
  const scrub = useCallback(
    (index: number | null) => onScrub(index === null ? null : (shown[index]?.month ?? null)),
    [onScrub, shown],
  );
  const pick = useCallback(
    (index: number) => {
      const month = shown[index]?.month;
      if (month !== undefined) onPick(month);
    },
    [onPick, shown],
  );
  return (
    <View>
      <View style={styles.padded}>
        <SectionTitle>Six months</SectionTitle>
        <Text variant="small" weight="medium" tone={change.tone} tabular>
          {change.text}
        </Text>
        {record && (
          <Text variant="small" tone="muted" tabular>
            Under budget in {record.under} of {formatCount(record.of, 'month')}
          </Text>
        )}
      </View>
      <SpendPlates
        months={shown}
        average={average}
        picked={picked === -1 ? null : picked}
        onScrub={scrub}
        onPick={pick}
      />
    </View>
  );
}

/** They stay with the period while a finger is on the chart. */
function Facts({ summary: { orderCount, feeTotal, total } }: { summary: Summary }) {
  return (
    <View style={statTiles}>
      <StatTile value={String(orderCount)} label={orderCount === 1 ? 'order' : 'orders'} />
      <StatTile
        value={formatRupees(feeTotal)}
        label="in fees"
        tone={feeTotal > 0 ? 'red' : 'bone'}
      />
      <StatTile
        value={orderCount === 0 ? '–' : formatRupees(total / orderCount)}
        label="an order"
      />
    </View>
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
        today={running ? toIndiaClock(now.getTime()).getUTCDate() : undefined}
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
  cards: { gap: tokens.space.xs, marginTop: tokens.space.xs },
  rail: {
    flexDirection: 'row',
    gap: tokens.space.sm,
    paddingHorizontal: tokens.space.screen,
    overflow: 'hidden',
  },
  facts: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xl },
  fact: { flexGrow: 1 },
});
