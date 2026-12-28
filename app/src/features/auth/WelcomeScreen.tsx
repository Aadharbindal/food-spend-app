import { router } from 'expo-router';
import { Image, StyleSheet, useWindowDimensions, View } from 'react-native';

import { Banner } from '@/ui/primitives/Banner';
import { Button } from '@/ui/primitives/Button';
import { Text } from '@/ui/primitives/Text';
import { StageScreen } from '@/ui/StageScreen';
import { tokens } from '@/ui/tokens';
import { Kadhai3D } from '@/ui/visuals/Kadhai3D';

import { useAuthGate } from './AuthGate';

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
        <>
          <Button
            kind="primary"
            label="Create account"
            onPress={() => router.navigate('/consent')}
          />
          <Button kind="secondary" label="Log in" onPress={() => router.navigate('/log-in')} />
        </>
      }
    >
      <Text variant="display" accessibilityRole="header">
        See where your food money goes
      </Text>
      <Text tone="muted" style={styles.note}>
        Every order, dish and fee from your invoices, in one place.
      </Text>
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
  note: { marginTop: tokens.space.xs },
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
