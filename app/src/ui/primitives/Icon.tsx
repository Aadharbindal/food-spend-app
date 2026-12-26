import type { LucideIcon } from 'lucide-react-native';
import { View } from 'react-native';

import { tokens, type ColorToken } from '../tokens';

export type IconProps = {
  /** A lucide-react-native icon, e.g. `Upload`. */
  icon: LucideIcon;
  size?: keyof Omit<typeof tokens.size.icon, 'stroke'>;
  color?: ColorToken;
  /**
   * What the icon says, for screen readers, when nothing next to it says it. Without a label
   * the icon is decoration and is hidden from them.
   */
  label?: string;
};

/** A thin line icon (stroke 1.75) in a token size and colour. */
export function Icon({ icon: Glyph, size = 'medium', color = 'bone', label }: IconProps) {
  const glyph = (
    <Glyph
      size={tokens.size.icon[size]}
      color={tokens.color[color]}
      strokeWidth={tokens.size.icon.stroke}
    />
  );
  if (label) {
    return (
      <View accessible accessibilityRole="image" accessibilityLabel={label}>
        {glyph}
      </View>
    );
  }
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      {glyph}
    </View>
  );
}
