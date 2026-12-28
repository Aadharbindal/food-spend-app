import { ArrowLeft } from 'lucide-react-native';
import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { dishImage, type DishCategory } from '@/lib/dishes';
import { leave } from '@/lib/leave';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { IconButton } from '@/ui/primitives/IconButton';
import { Photo } from '@/ui/primitives/Photo';
import { alpha, tokens } from '@/ui/tokens';
import { PlainPlate } from '@/ui/visuals/PlainPlate';

/** The photo fades into the page, so the name under it stays readable. */
const SHADE = [alpha(tokens.color.ink, 0.35), alpha(tokens.color.ink, 0), tokens.color.ink];
const SHADE_AT = [0, 0.4, 1];

export type PhotoHeaderProps = { category: DishCategory | null; children: ReactNode };

/** The top of a page about an order or a dish: its photo, the way back, and the words on it. */
export function PhotoHeader({ category, children }: PhotoHeaderProps) {
  const insets = useSafeAreaInsets();
  return (
    <View>
      <View style={styles.photo}>
        {category === null ? <PlainPlate /> : <Photo source={dishImage(category)} />}
        <GradientFill colors={SHADE} positions={SHADE_AT} />
      </View>
      {/* Before the words, as screen readers go through it. */}
      <View style={[styles.back, { top: insets.top + tokens.space.xs }]}>
        <IconButton icon={ArrowLeft} label="Back" onPress={leave} />
      </View>
      <View style={styles.text}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  photo: { height: tokens.size.orderPhoto, backgroundColor: tokens.color.graphite },
  /** The words start on the faded foot of the photo. */
  text: {
    marginTop: -tokens.space.xxxl,
    paddingHorizontal: tokens.space.screen,
    gap: tokens.space.xxs,
  },
  /** Its dark circle shows on the photo, so it keeps clear of the screen's edge. */
  back: { position: 'absolute', left: tokens.space.screen },
});
