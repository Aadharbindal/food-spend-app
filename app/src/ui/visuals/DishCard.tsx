import { Pressable, StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { dishImage, type DishCategory } from '@/lib/dishes';
import { formatMoney } from '@/lib/format';

import { GradientFill } from '../primitives/GradientFill';
import { Money } from '../primitives/Money';
import { Photo } from '../primitives/Photo';
import { dimmed } from '../primitives/pressed';
import { Text } from '../primitives/Text';
import { alpha, tokens } from '../tokens';
import { PlainPlate } from './PlainPlate';

export type DishCardProps = {
  name: string;
  totalPaise: number;
  onPress: () => void;
  /** 1 for the dish the user spent most on. */
  rank: number;
  /** From `dishCategory`; null when no photo fits, which shows the plain plate. */
  category: DishCategory | null;
  /** The phone's tilt in degrees, read once for all the cards on show (`DishRail`). */
  tilt: SharedValue<number>;
};

/** The shade over the photo's lower part, so the name and amount stay readable. */
const SHADE = [alpha(tokens.color.black, 0), alpha(tokens.color.black, 0.88)];
const SHADE_FROM = [0.42, 0.92];
/** How far (dp) the photo slides to each side: less than it reaches past the card's edge. */
const SHIFT = tokens.size.dishCard.width * tokens.size.dishCard.bleed * 0.95;
/** The card has a fixed size, so its text follows the system font scale only up to the cap. */
const MAX_SCALE = tokens.font.maxScale.tile;

/**
 * A top-dish tile (approved Home sample): the dish photo with its name and total. The photo is
 * larger than the card and slides a little as the phone tilts, as if seen through a window.
 */
export function DishCard({ name, totalPaise, onPress, rank, category, tilt }: DishCardProps) {
  const slide = useAnimatedStyle(() => ({
    transform: [{ translateX: (tilt.value / tokens.motion.parallax.maxTiltDeg) * SHIFT }],
  }));
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`Number ${rank}, ${name}, ${formatMoney(totalPaise)}`}
      style={(state) => [styles.card, dimmed(state)]}
    >
      {category === null ? (
        <PlainPlate />
      ) : (
        <Animated.View testID="dish-photo" style={[styles.photo, slide]}>
          <Photo source={dishImage(category)} />
        </Animated.View>
      )}
      <GradientFill colors={SHADE} positions={SHADE_FROM} />
      <View style={styles.caption}>
        <Text variant="body" weight="semibold" numberOfLines={1} maxFontSizeMultiplier={MAX_SCALE}>
          {name}
        </Text>
        <Money paise={totalPaise} size="lg" maxFontSizeMultiplier={MAX_SCALE} />
      </View>
    </Pressable>
  );
}

const BLEED = `${-tokens.size.dishCard.bleed * 100}%` as const;

const styles = StyleSheet.create({
  card: {
    width: tokens.size.dishCard.width,
    height: tokens.size.dishCard.height,
    borderRadius: tokens.radius.xxl,
    overflow: 'hidden',
    backgroundColor: tokens.color.graphite,
  },
  photo: { position: 'absolute', top: BLEED, bottom: BLEED, left: BLEED, right: BLEED },
  caption: {
    position: 'absolute',
    left: tokens.space.md,
    right: tokens.space.md,
    bottom: tokens.space.md,
  },
});
