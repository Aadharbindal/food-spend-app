import { router } from 'expo-router';
import { useMemo, useState, type ReactNode } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { spanText } from '@/features/insights/goalText';
import { useGoal, useQuietWeeks } from '@/features/insights/useGoal';
import { LoadFailed } from '@/features/orders/LoadFailed';
import { orderPhoto } from '@/features/orders/orderText';
import { useOrders, type OrderListRow } from '@/features/orders/queries';
import { StaleBanner } from '@/features/orders/StaleBanner';
import { useBudget } from '@/features/orders/useBudget';
import { usePullToRefresh } from '@/features/orders/usePullToRefresh';
import { budgetToday } from '@/lib/budget';
import { useNow } from '@/lib/foreground';
import { formatCount, formatRupees, indiaDayNumber } from '@/lib/format';
import { goalState } from '@/lib/goal';
import { leave } from '@/lib/leave';
import { WEEKDAYS } from '@/lib/orderDays';
import { dateOfDay, WEEK_DAYS } from '@/lib/periods';
import { monthOf } from '@/lib/summary';
import { weekOf, weekToShow, type Week, type WeekDay } from '@/lib/week';
import { BackHeader } from '@/ui/BackHeader';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import { tokens } from '@/ui/tokens';
import { SmallPlate } from '@/ui/visuals/SmallPlate';

import { budgetFact, changeFact, goalFact, weekTitle, type WeekFact } from './weekFacts';

const addInvoices = () => router.navigate('/upload');

/** One week: a plate for each day, and how it stands against the goal, the week before, the budget. */
export function WeekScreen() {
  const insets = useSafeAreaInsets();
  const query = useOrders();
  const pull = usePullToRefresh(query.refetch);
  const { data, error } = query;
  if (data === undefined && error !== null) {
    return (
      <LoadFailed
        title="Couldn’t load your week"
        error={error}
        busy={query.isFetching}
        onRetry={() => void query.refetch()}
        other={{ label: 'Back', onPress: leave }}
      />
    );
  }
  return (
    <View style={[styles.screen, { paddingTop: insets.top }]}>
      <BackHeader onBack={leave} />
      {data === undefined ? (
        <View
          accessible
          accessibilityLabel="Loading your week"
          accessibilityState={{ busy: true }}
          style={styles.content}
        >
          <Skeleton width="45%" height={tokens.size.h1.lineHeight} />
          <Skeleton width="100%" height={tokens.size.plates.height} radius="xl" />
        </View>
      ) : (
        <WeekPage orders={data} refreshControl={pull}>
          <StaleBanner query={query} />
        </WeekPage>
      )}
    </View>
  );
}

type WeekPageProps = {
  orders: OrderListRow[];
  refreshControl: ReturnType<typeof usePullToRefresh>;
  children: ReactNode;
};

function WeekPage({ orders, refreshControl, children }: WeekPageProps) {
  const now = useNow();
  const { goal } = useGoal();
  const { weeks: quietWeeks, add } = useQuietWeeks();
  const { budget } = useBudget();
  const [failed, setFailed] = useState(false);
  const today = indiaDayNumber(now);
  const start = weekToShow(today);
  const week = useMemo(() => weekOf(orders, start, today), [orders, start, today]);
  const last = start + WEEK_DAYS - 1;
  const quiet = quietWeeks.includes(start);
  const known = week.orderCount > 0 || quiet;
  const facts = useMemo(() => {
    const isQuiet = (monday: number) => quietWeeks.includes(monday);
    const before = start - WEEK_DAYS;
    const state = goal ? goalState(goal, orders, quietWeeks, today) : null;
    return [
      known ? goalFact(week, today > last, goal, state) : null,
      known ? changeFact(week, weekOf(orders, before, today), isQuiet(before)) : null,
      budget == null ? null : budgetFact(budgetToday(orders, new Date(now), budget), monthOf(now)),
    ].filter((fact) => fact !== null);
  }, [orders, week, known, goal, quietWeeks, budget, start, last, today, now]);
  const saidNothing = (save: NonNullable<typeof add>) => {
    setFailed(false);
    save(start).catch(() => setFailed(true));
  };
  return (
    <>
      <ScrollView
        testID="screen-scroll"
        showsVerticalScrollIndicator={false}
        refreshControl={refreshControl}
        contentContainerStyle={styles.content}
      >
        {children}
        <View>
          <Text tone="muted">{spanText(start, last)}</Text>
          <Text variant="h1" weight="bold" accessibilityRole="header">
            {weekTitle(week, quiet)}
          </Text>
        </View>
        <Days week={week} today={today} orders={orders} />
        {!known && (
          <Text tone="reading">
            Did you order? Add the invoices, and the week fills in. If you didn’t, well done.
          </Text>
        )}
        {facts.length > 0 && <Facts facts={facts} />}
      </ScrollView>
      <ScreenFooter>
        {failed && <ProblemText>It couldn’t be saved on this phone. Try again.</ProblemText>}
        <Button
          kind="primary"
          label={known ? 'Add an invoice I missed' : 'Add invoices'}
          onPress={addInvoices}
        />
        {/* Before its last day nobody can say that of a week. */}
        {!known && add && today >= last && (
          <Button kind="secondary" label="I didn’t order" onPress={() => saidNothing(add)} />
        )}
      </ScreenFooter>
    </>
  );
}

type DaysProps = { week: Week; today: number; orders: readonly OrderListRow[] };

/** Seven plates, and what they come to in the eighth place. */
function Days({ week, today, orders }: DaysProps) {
  return (
    <View style={styles.days}>
      {week.days.map((day) => (
        <Day key={day.day} {...day} toCome={day.day > today} orders={orders} />
      ))}
      <View style={[styles.day, styles.sum]}>
        {week.orderCount > 0 && (
          <View accessible style={styles.centred}>
            <Text variant="h3" tabular maxFontSizeMultiplier={tokens.font.maxScale.cell}>
              {formatRupees(week.total)}
            </Text>
            <Text variant="small" tone="muted" maxFontSizeMultiplier={tokens.font.maxScale.cell}>
              {formatCount(week.orderCount, 'order')}
            </Text>
          </View>
        )}
      </View>
    </View>
  );
}

type DayProps = WeekDay & { toCome: boolean; orders: readonly OrderListRow[] };

function Day({ day, total, orderIds, toCome, orders }: DayProps) {
  const name = WEEKDAYS[dateOfDay(day).getUTCDay()] ?? '';
  const ordered = orderIds.length > 0;
  const first = orders.find(({ id }) => id === orderIds[0]);
  const told = ordered
    ? `${formatCount(orderIds.length, 'order')}, ${formatRupees(total)}`
    : toCome
      ? 'still to come'
      : 'no order';
  return (
    <View accessible accessibilityLabel={`${name}, ${told}`} style={styles.day}>
      <SmallPlate
        category={ordered ? orderPhoto(first?.first_item ?? null) : null}
        faint={!ordered}
      />
      {ordered && (
        <Text
          variant="small"
          weight="semibold"
          tabular
          maxFontSizeMultiplier={tokens.font.maxScale.cell}
        >
          {formatRupees(total)}
        </Text>
      )}
      <Text variant="small" tone="muted" maxFontSizeMultiplier={tokens.font.maxScale.cell}>
        {name.slice(0, 3)}
      </Text>
    </View>
  );
}

function Facts({ facts }: { facts: WeekFact[] }) {
  return (
    <GlassCard style={styles.facts}>
      {facts.map(({ title, note, value, tone }, index) => (
        <View key={title} accessible style={[styles.fact, index > 0 && styles.line]}>
          <View style={styles.grow}>
            <Text weight="semibold">{title}</Text>
            <Text variant="small" tone="muted" tabular>
              {note}
            </Text>
          </View>
          {value !== '' && (
            <Text weight="bold" tone={tone} tabular>
              {value}
            </Text>
          )}
        </View>
      ))}
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  content: {
    gap: tokens.space.lg,
    paddingHorizontal: tokens.space.screen,
    paddingTop: tokens.space.xs,
  },
  days: { flexDirection: 'row', flexWrap: 'wrap', rowGap: tokens.space.sm },
  /** Four in a row. */
  day: { width: '25%', alignItems: 'center', paddingHorizontal: tokens.space.xxs },
  sum: { justifyContent: 'center' },
  centred: { alignItems: 'center' },
  facts: { paddingHorizontal: tokens.space.md },
  fact: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingVertical: tokens.space.sm,
  },
  line: { borderTopWidth: tokens.size.hairline, borderColor: tokens.color.glassBorder },
  grow: { flexGrow: 1, flexShrink: 1 },
});
