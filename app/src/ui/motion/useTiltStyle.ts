import { useAnimatedStyle } from 'react-native-reanimated';

import { tokens } from '../tokens';
import { useGyroTilt } from './useGyroTilt';

/**
 * The animated style that tilts a hero element with the phone (spec 7.7): seen from the parallax
 * perspective, turned by the gyroscope tilt. Level whenever the motion policy turns the gyroscope
 * off or `enabled` is false.
 */
export function useTiltStyle(enabled = true) {
  const { tiltX, tiltY } = useGyroTilt(enabled);
  return useAnimatedStyle(() => ({
    transform: [
      { perspective: tokens.motion.parallax.perspective },
      { rotateX: `${tiltX.value}deg` },
      { rotateY: `${tiltY.value}deg` },
    ],
  }));
}
