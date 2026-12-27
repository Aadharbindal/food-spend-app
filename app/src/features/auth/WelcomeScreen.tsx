import { router } from 'expo-router';
import { Image, StyleSheet, useWindowDimensions, View } from 'react-native';

import { Banner } from '@/ui/primitives/Banner';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Money } from '@/ui/primitives/Money';
import { Text } from '@/ui/primitives/Text';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { Kadhai3D } from '@/ui/visuals/Kadhai3D';

import { useAuthGate } from './AuthGate';

/** Invented figures, and labelled as such on the screen. */
const SAMPLE = { spent: 1842000, orders: 62, fees: 213000 };

const LOGO = require('../../../assets/visuals/logo-letter.webp');
/** Its width by its height. */
const LOGO_SHAPE = 0.49;

/** Welcome (screen 1). */
export function WelcomeScreen() {
  const { accountDeleted } = useAuthGate();
  return (
    <StageScreen
      header={<Brand />}
      stage={<Kadhai3D />}
      stageLeast={tokens.size.kadhai.least}
      banner={accountDeleted && <Banner message="Your account is deleted." />}
      footer={
        <Button kind="primary" label="Get started" onPress={() => router.navigate('/consent')} />
      }
    >
      <Text variant="display" accessibilityRole="header">
        See where your food money goes
      </Text>
      <Text tone="muted" style={styles.note}>
        Every order, dish and fee from your invoices, in one place.
      </Text>
      <Text variant="small" tone="muted" style={styles.sample}>
        Sample numbers
      </Text>
      <GlassCard style={styles.stats}>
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
      </GlassCard>
    </StageScreen>
  );
}

/** The film before this screen ends on the logo: here it is the first letter of the name. */
function Brand() {
  const { fontScale } = useWindowDimensions();
  const height = tokens.size.brand * fontScale;
  return (
    <View style={styles.brand} accessible accessibilityLabel="Spendish">
      <Image
        source={LOGO}
        style={[styles.logo, { height, width: height * LOGO_SHAPE }]}
        fadeDuration={0}
      />
      <Text variant="h1" weight="bold">
        pendish
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  stats: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    gap: tokens.space.md,
    marginTop: tokens.space.xs,
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.sm,
  },
  note: { marginTop: tokens.space.xs },
  sample: { marginTop: tokens.space.md },
  brand: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: tokens.size.hairline,
    minHeight: tokens.size.touchTarget,
  },
  /** Its foot reaches just under the letters. */
  logo: { marginBottom: tokens.size.hairline * 2 },
});
