import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { formatRupees } from '@/lib/format';
import { yearlySaving, type Pace } from '@/lib/habits';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

/** What ordering less often would save; `pace` is null for somebody who hardly orders. */
export function SavingsCard({ pace }: { pace: Pace | null }) {
  return (
    <GlassCard style={styles.card}>
      {pace === null ? (
        <>
          <Text variant="h3">What ordering less would save</Text>
          <Text tone="muted">
            You have not ordered often enough lately to say. It shows up here once you do.
          </Text>
        </>
      ) : (
        // A new pace starts the slider again.
        <Simulator key={`${pace.unit}-${pace.times}`} pace={pace} />
      )}
    </GlassCard>
  );
}

function Simulator({ pace }: { pace: Pace }) {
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
    </>
  );
}

const styles = StyleSheet.create({
  card: { gap: tokens.space.sm, padding: tokens.space.md },
  ends: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
});
