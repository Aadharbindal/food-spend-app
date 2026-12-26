import { useMemo, useState, type ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { dishCategory } from '@/lib/dishes';
import {
  formatCount,
  formatMoney,
  formatMonthLong,
  formatMonthShort,
  toIndiaClock,
} from '@/lib/format';
import { busiestWeekday, heaviestDay, heavyDayAbove } from '@/lib/orderDays';
import { summarise, type Summary } from '@/lib/summary';
import { Chip } from '@/ui/primitives/Chip';
import { Money } from '@/ui/primitives/Money';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';
import { DishRail } from '@/ui/visuals/DishRail';
import { Heatmap } from '@/ui/visuals/Heatmap';
import { SpendChart } from '@/ui/visuals/SpendChart';

import { firstMonth, monthChange } from './homeText';
import type { OrderListRow, useDishItems } from './queries';

export type HomeSummaryProps = {
  orders: OrderListRow[];
  dishItems: ReturnType<typeof useDishItems>;
  /** The clock (epoch ms): which month and day are the running ones. */
  asOf: number;
  /** Sits beside the month's name. */
  corner: ReactNode;
};

/** The month's numbers above the list: total, chart, top dishes, order days. */
export function HomeSummary({ orders, dishItems, asOf, corner }: HomeSummaryProps) {
  const now = useMemo(() => new Date(asOf), [asOf]);
  const items = dishItems.data;
  const summary = useMemo(() => summarise(orders, items ?? [], now), [orders, items, now]);
  return (
    <View style={styles.sections}>
      <Spending summary={summary} first={firstMonth(orders)} corner={corner} />
      <TopDishes
        dishes={summary.topDishes}
        state={items ? 'ready' : dishItems.isError ? 'failed' : 'loading'}
      />
      <OrderDays orders={orders} summary={summary} now={now} />
    </View>
  );
}

type SpendingProps = { summary: Summary; first: string | null; corner: ReactNode };

function Spending({ summary, first, corner }: SpendingProps) {
  const { months, average, feeTotal, orderCount } = summary;
  const [scrubbed, setScrubbed] = useState<number | null>(null);
  const index = scrubbed ?? months.length - 1;
  const month = months[index];
  if (month === undefined) return null;
  const change = monthChange(months, index, first);
  // The chips stay with the running month, so they name it while the heading is another one:
  // in short, as a longer text would wrap and move the page under the finger.
  const current = months.at(-1)?.month;
  const when =
    scrubbed === null || current === undefined ? 'this month' : `in ${formatMonthShort(current)}`;
  return (
    <View>
      <View style={styles.padded}>
        <View style={styles.monthRow}>
          <Text tone="muted" weight="medium" accessibilityRole="header" style={styles.month}>
            {formatMonthLong(month.month)}
          </Text>
          {corner}
        </View>
        <Money paise={month.total} size="hero" />
        <Text variant="small" weight="medium" tone={change.tone} tabular>
          {change.text}
        </Text>
      </View>
      <SpendChart months={months} average={average} onScrub={setScrubbed} />
      <View style={[styles.padded, styles.chips]}>
        {feeTotal > 0 && (
          <Chip label={`${formatMoney(feeTotal)} fees ${when}`} tone="fee" tabular />
        )}
        <Chip label={`${formatCount(orderCount, 'order')} ${when}`} tabular />
      </View>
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
          dishes={dishes.map(({ name, total }) => ({
            name,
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
  summary,
  now,
}: {
  orders: OrderListRow[];
  summary: Summary;
  now: Date;
}) {
  const month = summary.months.at(-1)?.month;
  if (month === undefined) return null;
  const heaviest = heaviestDay(summary.heat, month);
  const weekday = busiestWeekday(orders);
  return (
    <View style={styles.section}>
      <SectionTitle>Order days</SectionTitle>
      <Heatmap
        heat={summary.heat}
        heavyAbove={heavyDayAbove(orders, now)}
        month={month}
        today={toIndiaClock(now.getTime()).getUTCDate()}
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
  sections: { gap: tokens.space.xxl },
  padded: { paddingHorizontal: tokens.space.screen },
  /** Reaches into the margin, so that the settings icon itself is on it. */
  monthRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.xs,
    marginRight: tokens.space.corner - tokens.space.screen,
  },
  month: { flex: 1 },
  section: { paddingHorizontal: tokens.space.screen, gap: tokens.space.sm },
  sectionGap: { gap: tokens.space.sm },
  chips: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: tokens.space.xs,
    marginTop: tokens.space.sm,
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
