import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { alpha, shadow, tokens } from '../tokens';

const { thumb, gem, halo } = tokens.size.slider;
const { knob, emerald, emeraldLight, emeraldDeep, porcelain, black, white } = tokens.color;

/**
 * What a slider is held by: an emerald set in glazed porcelain, lit from the top left. `lift` goes
 * from 0 to 1 while a finger is on it: it comes nearer and its emerald lights up.
 */
export function SliderKnob({ lift }: { lift: SharedValue<number> }) {
  const nearer = useAnimatedStyle(() => ({
    transform: [{ scale: 1 + lift.value * tokens.motion.knobLift }],
  }));
  const lit = useAnimatedStyle(() => ({ opacity: lift.value }));
  return (
    <Animated.View style={[styles.knob, nearer]}>
      <Animated.View style={[styles.halo, lit]} />
      <View style={styles.body}>
        <View style={styles.gem}>
          <View style={styles.shine} />
        </View>
      </View>
    </Animated.View>
  );
}

const round = (size: number) => ({ width: size, height: size, borderRadius: size / 2 });
/** A ball lit from the top left. */
const lit = (light: string, colour: string, dark: string) =>
  `radial-gradient(circle at 34% 24%, ${light} 0%, ${colour} 48%, ${dark} 100%)`;

const styles = StyleSheet.create({
  knob: { ...round(thumb), alignItems: 'center', justifyContent: 'center' },
  halo: {
    ...round(thumb + 2 * halo),
    position: 'absolute',
    backgroundColor: alpha(emerald, 0.22),
  },
  body: {
    ...round(thumb),
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: porcelain,
    backgroundImage: lit(white, porcelain, knob.shade),
    boxShadow: shadow('thumb', black),
  },
  gem: {
    ...round(gem),
    backgroundColor: emeraldDeep,
    backgroundImage: lit(emeraldLight, emeraldDeep, knob.gemEdge),
    // The rim of the porcelain it is set in.
    boxShadow: `0 0 0 1.5px ${alpha(black, 0.28)}, 0 1px 0 2px ${alpha(white, 0.7)}`,
  },
  shine: {
    position: 'absolute',
    top: gem * 0.14,
    left: gem * 0.2,
    width: gem * 0.38,
    height: gem * 0.24,
    borderRadius: gem,
    backgroundColor: alpha(white, 0.8),
    transform: [{ rotate: '-28deg' }],
  },
});
