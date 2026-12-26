import { Image, StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { Text } from './Text';

const ORB = require('../../../assets/visuals/orb.webp');
const ORB_OFF = require('../../../assets/visuals/orb-off.webp');

export type AvatarProps = {
  /** One letter; nothing while it is not known. */
  initial: string;
  size: 'tab' | 'small' | 'large';
  /** Of a tab that is not open. */
  quiet?: boolean;
};

const { ring, gap } = tokens.size.avatar;

/** The user's initial on the glossy emerald ball. Decoration: what is around it says whose. */
export function Avatar({ initial, size, quiet = false }: AvatarProps) {
  const { ball, text } = tokens.size.avatar[size];
  return (
    <View
      testID="avatar"
      style={[styles.ring, { padding: gap }, quiet && styles.quiet]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <View style={[styles.ball, { width: ball, height: ball }]}>
        <Image
          source={quiet ? ORB_OFF : ORB}
          style={[styles.image, { width: ball, height: ball }]}
          fadeDuration={0}
        />
        <Text weight="extrabold" tone="onEmerald" allowFontScaling={false} style={text}>
          {initial}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  ring: {
    alignSelf: 'center',
    borderRadius: tokens.radius.pill,
    borderWidth: ring,
    borderColor: tokens.color.porcelain,
  },
  quiet: { borderColor: tokens.color.muted },
  ball: { alignItems: 'center', justifyContent: 'center' },
  image: { position: 'absolute' },
});
