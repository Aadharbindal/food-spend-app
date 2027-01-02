import { Image, StyleSheet, View } from 'react-native';

import { dishImage, type DishCategory } from '@/lib/dishes';

import { Photo } from '../primitives/Photo';
import { tokens } from '../tokens';

const PLATE = require('../../../assets/visuals/budget.webp');
const LIT = require('../../../assets/visuals/budget-on.webp');
const { dish } = tokens.size.smallPlate;

export type SmallPlateProps = {
  /** What lies on it; null: nothing. */
  category: DishCategory | null;
  /** Its rim shines emerald. */
  lit?: boolean;
  /** Nothing happened here: it steps back. */
  faint?: boolean;
};

/** The plate of Home, small, and as wide as its parent. Decoration: the words beside it say it all. */
export function SmallPlate({ category, lit = false, faint = false }: SmallPlateProps) {
  return (
    <View
      style={[styles.plate, faint && styles.faint]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Image source={lit ? LIT : PLATE} style={styles.picture} fadeDuration={0} />
      {category !== null && (
        <View style={styles.dish}>
          <Photo source={dishImage(category)} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  plate: { width: '100%', aspectRatio: 1, alignItems: 'center', justifyContent: 'center' },
  faint: { opacity: tokens.color.opacity.faintPlate },
  picture: { ...StyleSheet.absoluteFill, width: '100%', height: '100%' },
  dish: {
    width: `${dish * 100}%`,
    aspectRatio: 1,
    borderRadius: tokens.radius.pill,
    overflow: 'hidden',
  },
});
