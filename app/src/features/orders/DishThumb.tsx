import { StyleSheet, View } from 'react-native';

import { dishImage, type DishCategory } from '@/lib/dishes';
import { Photo } from '@/ui/primitives/Photo';
import { tokens } from '@/ui/tokens';
import { PlainPlate } from '@/ui/visuals/PlainPlate';

/** The small photo at the start of a row: decoration, the row says the name. */
export function DishThumb({ category }: { category: DishCategory | null }) {
  return (
    <View
      style={styles.thumb}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {category === null ? <PlainPlate /> : <Photo source={dishImage(category)} />}
    </View>
  );
}

const styles = StyleSheet.create({
  thumb: {
    width: tokens.size.thumb,
    height: tokens.size.thumb,
    borderRadius: tokens.radius.md,
    overflow: 'hidden',
    backgroundColor: tokens.color.graphite,
  },
});
