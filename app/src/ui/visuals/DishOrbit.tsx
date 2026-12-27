import { Image, StyleSheet, View, type ImageSourcePropType } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { useVisualClock } from '../motion/useVisualClock';
import { alpha, tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { orbitOf, orbitPlace, type Orbit } from './orbit';

const LOGO = require('../../../assets/visuals/logo.webp');
const DISHES: ImageSourcePropType[] = [
  require('../../../assets/dishes/biryani.webp'),
  require('../../../assets/dishes/dosa.webp'),
  require('../../../assets/dishes/pizza.webp'),
  require('../../../assets/dishes/coffee_cold.webp'),
  require('../../../assets/dishes/momos.webp'),
  require('../../../assets/dishes/gulab_jamun.webp'),
];

/** Sign-in's picture: the logo, and dishes that go round it, upright. Decoration. */
export function DishOrbit() {
  const [size, onLayout] = useLayoutSize();
  const { ref, seconds } = useVisualClock();
  const orbit = orbitOf(size);
  return (
    <Animated.View
      ref={ref}
      testID="dish-orbit"
      onLayout={onLayout}
      style={styles.stage}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      {size.width > 0 && (
        <>
          <View
            style={[styles.path, { width: orbit.across * 2, height: orbit.down * 2 }]}
            testID="orbit-path"
          />
          <Image
            source={LOGO}
            fadeDuration={0}
            style={[styles.logo, { width: orbit.logo, height: orbit.logo }]}
          />
          {DISHES.map((dish, index) => (
            <Dish
              key={index}
              image={dish}
              start={index / DISHES.length}
              orbit={orbit}
              seconds={seconds}
            />
          ))}
        </>
      )}
    </Animated.View>
  );
}

type DishProps = {
  image: ImageSourcePropType;
  /** Where on the round it starts, 0 to 1. */
  start: number;
  orbit: Orbit;
  seconds: SharedValue<number>;
};

function Dish({ image, start, orbit, seconds }: DishProps) {
  const place = useAnimatedStyle(() => {
    const { x, y, scale, light, front } = orbitPlace(orbit, start, seconds.value);
    return {
      opacity: light,
      zIndex: front ? 2 : 0,
      transform: [{ translateX: x }, { translateY: y }, { scale }],
    };
  });
  return (
    <Animated.View style={[styles.dish, { width: orbit.dish, height: orbit.dish }, place]}>
      <Image source={image} style={styles.photo} fadeDuration={0} />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  path: {
    position: 'absolute',
    borderRadius: '50%',
    borderWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.emerald, 0.18),
  },
  logo: { zIndex: 1 },
  dish: {
    position: 'absolute',
    padding: tokens.size.avatar.gap,
    borderRadius: tokens.radius.pill,
    backgroundColor: tokens.color.ink,
    borderWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.porcelain, 0.3),
  },
  photo: { flex: 1, width: '100%', borderRadius: tokens.radius.pill },
});
