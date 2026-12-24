import { Image, StyleSheet, View } from 'react-native';

import { dishImage, type DishCategory } from '@/lib/dishes';
import { formatMoney } from '@/lib/format';

import { GradientFill } from '../primitives/GradientFill';
import { Money } from '../primitives/Money';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { PlainPlate } from './PlainPlate';

export type DishCardProps = {
  name: string;
  totalPaise: number;
  /** 1 for the dish the user spent most on. */
  rank: number;
  /** From `dishCategory`; null when no photo fits, which shows the plain plate. */
  category: DishCategory | null;
};

/** The shade over the photo's lower part, so the name and amount stay readable. */
const SHADE = [alpha(tokens.color.black, 0), alpha(tokens.color.black, 0.88)];
const SHADE_FROM = [0.32, 1];
/** The card has a fixed size, so its text follows the system font scale only up to the cap. */
const MAX_SCALE = tokens.font.maxScale.tile;

/** A top-dish tile (approved Home mockup): the dish photo, its rank, name and total. */
export function DishCard({ name, totalPaise, rank, category }: DishCardProps) {
  return (
    <View
      accessible
      accessibilityLabel={`Number ${rank}, ${name}, ${formatMoney(totalPaise)}`}
      style={styles.card}
    >
      {category === null ? (
        <PlainPlate />
      ) : (
        <Image source={dishImage(category)} style={StyleSheet.absoluteFill} resizeMode="cover" />
      )}
      <GradientFill colors={SHADE} positions={SHADE_FROM} />
      <View style={styles.rank}>
        <Text variant="caption" weight="extrabold" tabular maxFontSizeMultiplier={MAX_SCALE}>
          #{rank}
        </Text>
      </View>
      <View style={styles.caption}>
        <Text variant="small" weight="semibold" numberOfLines={2} maxFontSizeMultiplier={MAX_SCALE}>
          {name}
        </Text>
        <Money paise={totalPaise} size="md" maxFontSizeMultiplier={MAX_SCALE} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    width: tokens.size.dishCard.width,
    height: tokens.size.dishCard.height,
    borderRadius: tokens.radius.xl,
    overflow: 'hidden',
    backgroundColor: tokens.color.graphite,
  },
  rank: {
    position: 'absolute',
    top: tokens.space.xs,
    left: tokens.space.xs,
    paddingHorizontal: tokens.space.xs,
    paddingVertical: tokens.space.xxs / 2,
    borderRadius: tokens.radius.xs,
    backgroundColor: alpha(tokens.color.black, 0.62),
  },
  caption: {
    position: 'absolute',
    left: tokens.space.sm,
    right: tokens.space.sm,
    bottom: tokens.space.sm,
  },
});
