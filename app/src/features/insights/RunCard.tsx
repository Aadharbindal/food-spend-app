import { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { runChange } from '@/features/orders/homeText';
import type { OrderListRow } from '@/features/orders/queries';
import { formatMonthLong, formatRupees } from '@/lib/format';
import { monthRun, spentBy } from '@/lib/insights';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { alpha, tokens } from '@/ui/tokens';
import { RunChart } from '@/ui/visuals/RunChart';

import { describeRun, runUntil } from './insightsText';

export type RunCardProps = { orders: OrderListRow[]; now: Date; month: string };

/** How the month adds up day by day, against the one before it, and where it is heading. */
export function RunCard({ orders, now, month }: RunCardProps) {
  const run = useMemo(() => monthRun(orders, now, month), [orders, now, month]);
  const [scrubbed, setScrubbed] = useState<number | null>(null);
  const day = scrubbed === null ? run.spent.length : Math.min(scrubbed + 1, run.spent.length);
  const change = runChange(run, day);
  return (
    <GlassCard>
      <View style={styles.words}>
        <Text variant="small" tone="reading">
          {runUntil(run, day)}
        </Text>
        <Money paise={spentBy(run.spent, day)} size="hero" />
        <Text variant="small" weight="medium" tone={change.tone} tabular>
          {change.text}
        </Text>
      </View>
      <RunChart
        // Another month draws itself anew.
        key={month}
        now={run.spent}
        before={run.before?.spent ?? null}
        heading={run.heading}
        days={run.days}
        label={describeRun(run)}
        onScrub={setScrubbed}
      />
      <View style={styles.legend}>
        <Key colour={tokens.color.emerald} name={formatMonthLong(month)} />
        {run.before && (
          <Key colour={alpha(tokens.color.bone, 0.4)} name={formatMonthLong(run.before.month)} />
        )}
      </View>
      {run.heading !== null && (
        <View style={styles.heading}>
          <Text tone="reading">
            At this pace, {formatMonthLong(month)} ends at about{' '}
            <Text weight="bold" tabular>
              {formatRupees(run.heading)}
            </Text>
          </Text>
        </View>
      )}
    </GlassCard>
  );
}

function Key({ colour, name }: { colour: string; name: string }) {
  return (
    <View style={styles.key}>
      <View style={[styles.line, { backgroundColor: colour }]} />
      <Text variant="small" tone="muted">
        {name}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  words: { paddingHorizontal: tokens.space.md, paddingTop: tokens.space.md },
  legend: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: tokens.space.md,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
  },
  key: { flexDirection: 'row', alignItems: 'center', gap: tokens.space.xs },
  line: {
    width: tokens.space.md,
    height: tokens.size.chart.line,
    borderRadius: tokens.radius.pill,
  },
  heading: {
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
    borderTopWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
});
