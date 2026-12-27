import { StyleSheet } from 'react-native';
import Animated, { useAnimatedStyle } from 'react-native-reanimated';

import { useVisualClock } from '../motion/useVisualClock';
import { tokens } from '../tokens';

const ENVELOPE = require('../../../assets/visuals/envelope.webp');
const { by, pace } = tokens.motion.envelope;

/** The code step's picture: an open envelope with the code coming out, afloat. Decoration. */
export function Envelope() {
  const { ref, seconds } = useVisualClock();
  const float = useAnimatedStyle(() => ({
    transform: [{ translateY: Math.sin(seconds.value * pace) * by }],
  }));
  return (
    <Animated.View
      ref={ref}
      testID="envelope"
      style={styles.stage}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Animated.Image
        source={ENVELOPE}
        resizeMode="contain"
        fadeDuration={0}
        style={[styles.picture, float]}
      />
    </Animated.View>
  );
}

const { most } = tokens.size.envelope;
const styles = StyleSheet.create({
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: tokens.space.xs },
  picture: { width: '100%', height: '100%', maxWidth: most, maxHeight: most },
});
