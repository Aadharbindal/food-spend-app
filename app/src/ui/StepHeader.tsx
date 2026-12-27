import { ArrowLeft } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { IconButton } from './primitives/IconButton';
import { Text } from './primitives/Text';
import { tokens } from './tokens';

/** Signing up: what we take, signing in, a name. */
const STEPS = [1, 2, 3] as const;

export type StepHeaderProps = {
  step: (typeof STEPS)[number];
  /** Without it there is no way back. */
  onBack?: () => void;
};

/** The top of a sign-up screen: the way back, and how far along the user is. */
export function StepHeader({ step, onBack }: StepHeaderProps) {
  return (
    <View style={[styles.header, onBack === undefined && styles.alone]}>
      {onBack && <IconButton icon={ArrowLeft} label="Back" onPress={onBack} />}
      <View style={styles.steps} accessible accessibilityLabel={`Step ${step} of ${STEPS.length}`}>
        {STEPS.map((each) => (
          <View key={each} style={[styles.bar, each <= step && styles.reached]} />
        ))}
        <Text variant="small" weight="medium" tone="muted" tabular>
          {step} of {STEPS.length}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: tokens.size.touchTarget,
    paddingLeft: tokens.space.corner,
    paddingRight: tokens.space.md,
  },
  alone: { paddingLeft: tokens.space.md },
  steps: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: tokens.space.xs },
  bar: {
    flex: 1,
    height: tokens.size.stepBar,
    borderRadius: tokens.radius.pill,
    backgroundColor: tokens.color.plateRim,
  },
  reached: { backgroundColor: tokens.color.emerald },
});
