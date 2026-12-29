import { router } from 'expo-router';
import { Image, Pressable, StyleSheet, View } from 'react-native';

import { formatMonthLong } from '@/lib/format';
import { dishCategory, dishImage } from '@/lib/dishes';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { tokens } from '@/ui/tokens';

const PLATE = require('../../../assets/visuals/budget.webp');

/** The way to the picture of a month, with that month's dish on a plate. */
export function MonthOffer({ month, dish }: { month: string; dish: string | null }) {
  const category = dish === null ? null : dishCategory(dish);
  const title = `${formatMonthLong(month)} on a plate`;
  const about = 'A picture to send to friends';
  return (
    <Pressable
      onPress={() => router.navigate('/share-month')}
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${about}`}
      style={dimmed}
    >
      <GlassCard style={styles.card}>
        <View style={styles.text}>
          <Text variant="readingTitle">{title}</Text>
          <Text variant="small" tone="muted">
            {about}
          </Text>
        </View>
        <View style={styles.plate}>
          <Image testID="offer-plate" source={PLATE} style={styles.china} fadeDuration={0} />
          {category !== null && (
            <Image source={dishImage(category)} style={styles.dish} fadeDuration={0} />
          )}
        </View>
      </GlassCard>
    </Pressable>
  );
}

const { height, plate } = tokens.size.offer;
const DISH = plate * tokens.size.poster.plate.dish;

const styles = StyleSheet.create({
  card: {
    minHeight: height,
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    paddingLeft: tokens.space.md,
    // As much as there is above and below the plate.
    paddingRight: (height - plate) / 2,
  },
  text: { flex: 1, gap: tokens.space.xxs, paddingVertical: tokens.space.md },
  plate: { width: plate, height: plate, alignItems: 'center', justifyContent: 'center' },
  china: { position: 'absolute', width: plate, height: plate },
  dish: { width: DISH, height: DISH, borderRadius: DISH / 2 },
});
