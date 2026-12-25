import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { Banner } from '@/ui/primitives/Banner';
import { Button } from '@/ui/primitives/Button';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { Kadhai3D } from '@/ui/visuals/Kadhai3D';

import { useAuthGate } from './AuthGate';

/** Invented figures, and labelled as such on the screen. */
const SAMPLE = { spent: 1842000, orders: 62, fees: 213000 };

/** Welcome (screen 1). */
export function WelcomeScreen() {
  const { accountDeleted } = useAuthGate();
  return (
    <StageScreen
      stage={<Kadhai3D />}
      stageLeast={tokens.size.kadhai.least}
      banner={accountDeleted && <Banner message="Your account is deleted." />}
      footer={
        <Button kind="primary" label="Get started" onPress={() => router.navigate('/consent')} />
      }
    >
      <Text variant="small" tone="muted">
        Sample numbers
      </Text>
      <View style={styles.stats}>
        <View accessible>
          <Money paise={SAMPLE.spent} size="lg" />
          <Text variant="small" tone="muted">
            in 6 months
          </Text>
        </View>
        <View accessible>
          <Text variant="h2" tabular>
            {SAMPLE.orders}
          </Text>
          <Text variant="small" tone="muted">
            orders
          </Text>
        </View>
        <View accessible>
          <Money paise={SAMPLE.fees} size="lg" tone="fee" />
          <Text variant="small" tone="muted">
            in fees
          </Text>
        </View>
      </View>
      <Text variant="display" accessibilityRole="header">
        See where your food money goes
      </Text>
      <Text tone="muted" style={styles.note}>
        Your numbers stay private.
      </Text>
    </StageScreen>
  );
}

const styles = StyleSheet.create({
  stats: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    gap: tokens.space.md,
    marginTop: tokens.space.xs,
    marginBottom: tokens.space.lg,
  },
  note: { marginTop: tokens.space.xs },
});
