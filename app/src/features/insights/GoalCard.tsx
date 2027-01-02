import { StyleSheet, View } from 'react-native';

import { formatCount, formatRupees } from '@/lib/format';
import type { Goal, GoalPeriod, GoalState } from '@/lib/goal';
import { Pill } from '@/ui/primitives/Pill';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';
import { SmallPlate } from '@/ui/visuals/SmallPlate';

import { dayMonth, goalText, runningText } from './goalText';

export type GoalCardProps = { goal: Goal; state: GoalState; onChange: () => void };

/** What the goal has saved, the last weeks (or months) on a plate each, and the one that runs. */
export function GoalCard({ goal, state, onChange }: GoalCardProps) {
  const { unit, target } = goal;
  const { saved, counted, past, running } = state;
  return (
    <>
      <View accessible>
        <Text tone="reading">Your goal: {goalText(goal)}</Text>
        {counted > 0 ? (
          <>
            <Text variant="hero" tone="emerald" tabular>
              {formatRupees(saved)}
            </Text>
            <Text variant="small" tone="muted">
              saved in {formatCount(counted, unit)}
            </Text>
          </>
        ) : (
          <Text variant="small" tone="muted">
            The first {unit} that counts is the one from {dayMonth(goal.from)}. What you save shows
            here once it is over.
          </Text>
        )}
      </View>
      {past.length > 0 && (
        <View style={styles.past}>
          {past.map((period) => (
            <Past key={period.start} {...period} target={target} />
          ))}
        </View>
      )}
      <View style={styles.now}>
        <View accessible style={styles.grow}>
          <Text weight="semibold">This {unit}</Text>
          <Text variant="small" tone={running.left < 0 ? 'red' : 'muted'} tabular>
            {runningText(running)}
          </Text>
        </View>
        <Pill label="Change goal" onPress={onChange} />
      </View>
    </>
  );
}

function Past({ start, orders, target }: GoalPeriod & { target: number }) {
  const kept = orders !== null && orders <= target;
  return (
    <View accessible style={styles.period}>
      <View style={styles.plate}>
        <SmallPlate category={null} lit={kept} faint={orders === null} />
      </View>
      <Text
        variant="small"
        weight="semibold"
        tone={orders === null ? 'muted' : kept ? 'emerald' : 'red'}
        tabular
        maxFontSizeMultiplier={tokens.font.maxScale.cell}
      >
        {orders === null ? 'None added' : formatCount(orders, 'order')}
      </Text>
      <Text variant="caption" tone="muted" maxFontSizeMultiplier={tokens.font.maxScale.cell}>
        {dayMonth(start)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  past: { flexDirection: 'row', gap: tokens.space.xs },
  /** A quarter each, also while there are fewer. */
  period: { width: '23%', alignItems: 'center' },
  plate: { alignSelf: 'stretch', marginBottom: tokens.space.xxs },
  now: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingTop: tokens.space.sm,
    borderTopWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
  },
  grow: { flexGrow: 1 },
});
