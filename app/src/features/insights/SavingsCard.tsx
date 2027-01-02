import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { formatRupees, indiaDayNumber } from '@/lib/format';
import { goalState, makeGoal, type Goal } from '@/lib/goal';
import { yearlySaving, type Pace } from '@/lib/habits';
import type { OrderRow } from '@/lib/summary';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import { GoalCard } from './GoalCard';
import { useGoal, useQuietWeeks } from './useGoal';

export type SavingsCardProps = {
  /** Null for somebody who hardly orders. */
  pace: Pace | null;
  orders: readonly Pick<OrderRow, 'ordered_at'>[];
  now: Date;
};

/** What ordering less often would save, and once the user made that their goal, how it goes. */
export function SavingsCard({ pace, orders, now }: SavingsCardProps) {
  const { goal, change } = useGoal();
  const { weeks } = useQuietWeeks();
  const [changing, setChanging] = useState(false);
  const [failed, setFailed] = useState(false);
  const today = indiaDayNumber(now.getTime());
  const save =
    change &&
    ((next: Goal | null) => {
      setFailed(false);
      change(next).then(
        () => setChanging(false),
        () => setFailed(true),
      );
    });
  return (
    <GlassCard style={styles.card}>
      {goal && !changing ? (
        <GoalCard
          goal={goal}
          state={goalState(goal, orders, weeks, today)}
          onChange={() => setChanging(true)}
        />
      ) : pace === null ? (
        <>
          <Text variant="h3">What ordering less would save</Text>
          <Text tone="muted">
            You have not ordered often enough lately to say. It shows up here once you do.
          </Text>
        </>
      ) : (
        // A new pace starts the slider again.
        <Simulator
          key={`${pace.unit}-${pace.times}`}
          pace={pace}
          onGoal={save && ((target) => save(makeGoal(pace, target, today)))}
        />
      )}
      {goal && changing && (
        <View style={styles.links}>
          <TextLink label="Keep my goal" onPress={() => setChanging(false)} />
          <TextLink label="Remove my goal" onPress={() => save?.(null)} />
        </View>
      )}
      {failed && <ProblemText>It couldn’t be saved on this phone. Try again.</ProblemText>}
    </GlassCard>
  );
}

type SimulatorProps = {
  pace: Pace;
  /** Makes this many orders the goal; undefined where there can be none. */
  onGoal: ((target: number) => void) | undefined;
};

function Simulator({ pace, onGoal }: SimulatorProps) {
  const { unit, times } = pace;
  const [target, setTarget] = useState(times - 1);
  const less = times - target;
  const saved = yearlySaving(pace, target);
  const change =
    less === 0
      ? 'Order as often as now'
      : target === 0
        ? 'Stop ordering in'
        : `Order ${less === 1 ? 'one time' : `${less} times`} less a ${unit}`;
  return (
    <>
      <View accessible accessibilityLiveRegion="polite">
        <Text tone="reading">{change}</Text>
        <Text variant="hero" tone="emerald" tabular>
          {formatRupees(saved)}
        </Text>
        <Text variant="small" tone="muted">
          saved in a year
        </Text>
      </View>
      <View>
        <View style={styles.ends}>
          <Text weight="semibold" tabular>
            {times} a {unit} now
          </Text>
          <Text weight="semibold" tone="emerald" tabular>
            {target} a {unit}
          </Text>
        </View>
        <StepSlider
          label={`Orders a ${unit}`}
          value={target}
          max={times}
          valueText={`${target} a ${unit}, ${formatRupees(saved)} saved in a year`}
          onChange={setTarget}
        />
      </View>
      {onGoal && (
        <Button
          kind="primary"
          label="Make it my goal"
          disabled={less === 0}
          onPress={() => onGoal(target)}
        />
      )}
    </>
  );
}

const styles = StyleSheet.create({
  card: { gap: tokens.space.sm, padding: tokens.space.md },
  links: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center' },
  ends: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
});
