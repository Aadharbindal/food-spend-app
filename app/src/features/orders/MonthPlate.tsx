import { useMemo } from 'react';
import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { budgetState, type BudgetState } from '@/lib/budget';
import {
  formatMoney,
  formatMonthLong,
  formatPercent,
  formatRupees,
  toIndiaClock,
} from '@/lib/format';
import { monthRun } from '@/lib/insights';
import { slipsOf } from '@/lib/slips';
import { ALL_MONTHS, monthOf, type Period } from '@/lib/summary';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Money } from '@/ui/primitives/Money';
import { Pill } from '@/ui/primitives/Pill';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';
import { BudgetPlate } from '@/ui/visuals/BudgetPlate';
import { daylight, lightAt } from '@/ui/visuals/daylight';
import { PlateGlow } from '@/ui/visuals/PlateGlow';
import { SlipCurtain, useCurtainGrowth } from '@/ui/visuals/SlipCurtain';

import type { OrderListRow } from './queries';
import type { Budget } from './useBudget';

export type MonthPlateProps = Pick<Budget, 'budget'> & {
  orders: OrderListRow[];
  now: Date;
  period: Period;
  /** Spent in the period. */
  total: number;
  /** What a month usually costs; null when no month is over yet. */
  usual: number | null;
  /** Opens the budget; undefined where it cannot be changed. */
  onBudget: (() => void) | undefined;
};

/**
 * What was spent, on a plate whose rim fills up to the budget, or to the usual month without one. The
 * light of the day is behind it, and a slip about today hangs over it, whatever the month.
 */
export function MonthPlate(props: MonthPlateProps) {
  const { orders, now, period, total, budget, usual, onBudget } = props;
  const oneMonth = period !== ALL_MONTHS;
  const limit = oneMonth ? (budget ?? usual) : null;
  const share = limit === null || limit === 0 ? 0 : total / limit;
  const of =
    limit === null
      ? null
      : budget == null
        ? `usually ${formatRupees(limit)}`
        : `of ${formatRupees(limit)}`;
  const slips = useMemo(() => slipsOf(orders, now, budget ?? null), [orders, now, budget]);
  const light = useMemo(() => {
    const clock = toIndiaClock(now.getTime());
    return daylight(clock.getUTCHours() + clock.getUTCMinutes() / 60);
  }, [now]);
  const { width } = useWindowDimensions();
  const radius = Math.min(tokens.size.budgetPlate.most, width) / 2;
  const at = lightAt(light, radius);
  const plateTop = tokens.size.curtain.shows + useCurtainGrowth();
  return (
    <View>
      <PlateGlow light={light} x={width / 2 + at.x} y={plateTop + radius + at.y} />
      <SlipCurtain slips={slips} light={light} />
      <BudgetPlate share={share} over={budget != null && share >= 1} light={light}>
        <View
          accessible
          accessibilityLabel={['Spent', formatMoney(total), of].filter(Boolean).join(' ')}
          style={styles.words}
        >
          <Text variant="small" tone="muted" maxFontSizeMultiplier={ON_PLATE}>
            Spent
          </Text>
          <Money paise={total} size="hero" maxFontSizeMultiplier={ON_PLATE} />
          {of !== null && (
            <Text variant="small" tone="muted" tabular maxFontSizeMultiplier={ON_PLATE}>
              {of}
            </Text>
          )}
        </View>
      </BudgetPlate>
      {oneMonth && budget !== undefined && (
        <BudgetCard {...{ orders, now, budget, usual, onBudget }} month={period} />
      )}
    </View>
  );
}

const ON_PLATE = tokens.font.maxScale.tile;

type BudgetCardProps = Pick<MonthPlateProps, 'orders' | 'now' | 'usual' | 'onBudget'> & {
  month: string;
  budget: number | null;
};

/** How the month stands against the budget, and the way to change it. */
function BudgetCard({ orders, now, month, budget, usual, onBudget }: BudgetCardProps) {
  const running = month === monthOf(now.getTime());
  // A month that is over cannot be budgeted any more.
  if (budget === null && !running) return null;
  const run = monthRun(orders, now, month);
  const state = budget === null ? null : budgetState(run, budget, running);
  const over = state !== null && state.left < 0;
  return (
    <GlassCard style={styles.card}>
      <View accessible style={styles.text}>
        <Text
          variant="readingTitle"
          tone={state === null ? 'bone' : over ? 'red' : 'emerald'}
          tabular
        >
          {state === null
            ? 'Set a monthly budget'
            : `${formatRupees(Math.abs(state.left))} ${over ? 'over' : running ? 'left' : 'under'}`}
        </Text>
        <Text variant="small" tone="muted" tabular>
          {state !== null
            ? standing(state, month, run.days)
            : usual === null
              ? 'See each day how much is left.'
              : `You usually spend ${formatRupees(usual)}.`}
        </Text>
      </View>
      {onBudget && (
        <Pill
          label={budget === null ? 'Set' : 'Change'}
          hint="your monthly budget"
          onPress={onBudget}
        />
      )}
    </GlassCard>
  );
}

function standing(state: BudgetState, month: string, days: number): string {
  const { share, nearly, usedUpOn, perDay } = state;
  const name = formatMonthLong(month);
  if (usedUpOn !== null) return `Used up on ${usedUpOn} ${name}`;
  if (perDay === null) return `${formatPercent(share)} of the budget used in ${name}`;
  const daily = `${formatRupees(perDay)} a day`;
  return nearly ? `${formatPercent(share)} used · ${daily}` : `${daily} until ${days} ${name}`;
}

const styles = StyleSheet.create({
  words: { alignItems: 'center' },
  card: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: tokens.space.sm,
    marginHorizontal: tokens.space.screen,
    marginTop: tokens.space.xs,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
  },
  text: { flexGrow: 1, flexShrink: 1, flexBasis: tokens.size.dishCard.width },
});
