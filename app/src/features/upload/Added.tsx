import { impactAsync, ImpactFeedbackStyle } from 'expo-haptics';
import { useEffect, useMemo, type ReactNode } from 'react';
import { ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dishImage } from '@/lib/dishes';
import { formatCount, formatMoney } from '@/lib/format';
import { CountUp } from '@/ui/primitives/CountUp';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { Text } from '@/ui/primitives/Text';
import { ScreenFooter } from '@/ui/ScreenFooter';
import type { Tone } from '@/ui/tones';
import { tokens } from '@/ui/tokens';
import { SuccessTile } from '@/ui/visuals/SuccessTile';

import type { BatchResult } from './batchResult';

export type AddedProps = {
  result: BatchResult;
  footer: ReactNode;
  /** There is more on the screen than the reward, so the picture gives up height. */
  crowded: boolean;
  children: ReactNode;
};

/** The reward: the tile lands, and what the batch added stands under it. */
export function Added({ result, footer, crowded, children }: AddedProps) {
  const { orders, spent, dishes, fees, photos } = result;
  const insets = useSafeAreaInsets();
  const { height: window } = useWindowDimensions();
  const { height } = tokens.size.successTile;
  const { least, share } = crowded ? tokens.size.successTile.crowded : tokens.size.successTile;
  const images = useMemo(() => photos.map(dishImage), [photos]);
  useEffect(() => {
    // A phone without a vibrator has nothing to say about it.
    impactAsync(ImpactFeedbackStyle.Light).catch(() => undefined);
  }, []);
  return (
    <View style={styles.screen}>
      <ScrollView testID="screen-scroll" contentContainerStyle={{ paddingTop: insets.top }}>
        <SuccessTile
          images={images}
          playKey="added"
          height={Math.min(height, Math.max(least, window * share))}
        />
        <View style={styles.body}>
          <View
            accessible
            accessibilityRole="header"
            accessibilityLabel={`${formatCount(orders, 'order')} added`}
            style={styles.count}
          >
            <CountUp variant="hero" to={orders} format={(count) => `+${count}`} />
            <Text variant="h3">{orders === 1 ? 'order added' : 'orders added'}</Text>
          </View>
          <View style={styles.facts}>
            <Fact {...MONEY} value={spent} label="spent" />
            <Fact {...COUNT} value={dishes} label={dishes === 1 ? 'dish' : 'dishes'} />
            <Fact {...MONEY} value={fees} label="in fees" tone={fees > 0 ? 'fee' : 'neutral'} />
          </View>
          {children}
          <Text variant="small" tone="muted" style={styles.centred}>
            Encrypted, and deleted after 30 days.
          </Text>
        </View>
      </ScrollView>
      <ScreenFooter>{footer}</ScreenFooter>
    </View>
  );
}

/** How a fact is written, and the steps it counts up in: whole rupees for money. */
const MONEY = { format: formatMoney, step: 100 };
const COUNT = { format: String, step: 1 };

type FactProps = typeof MONEY & { value: number; label: string; tone?: Tone };

function Fact({ value, format, step, label, tone = 'neutral' }: FactProps) {
  return (
    <GlassCard tone={tone} style={styles.fact}>
      <View accessible accessibilityLabel={`${format(value)} ${label}`} style={styles.factText}>
        <CountUp
          variant="h3"
          tone={tone === 'fee' ? 'red' : 'bone'}
          to={value}
          step={step}
          format={format}
        />
        <Text variant="small" tone="muted">
          {label}
        </Text>
      </View>
    </GlassCard>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: tokens.color.ink },
  body: {
    gap: tokens.space.lg,
    paddingHorizontal: tokens.space.screen,
    // Under it the footer keeps its own distance.
    paddingTop: tokens.space.lg,
  },
  count: { alignItems: 'center' },
  centred: { textAlign: 'center' },
  /** Three side by side; with large text they go under each other. */
  facts: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
  fact: { flexGrow: 1 },
  factText: { alignItems: 'center', padding: tokens.space.sm },
});
