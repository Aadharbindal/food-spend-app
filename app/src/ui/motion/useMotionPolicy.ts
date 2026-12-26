import * as Device from 'expo-device';
import { useReducedMotion } from 'react-native-reanimated';

/**
 * What motion the app may use on this phone (spec 7.7). Every animation reads this:
 * - `reduced`: the system "Reduce motion" setting is on. Render the end state, animate nothing.
 * - `lowRam`: the phone has under 3 GiB of RAM. Glow and parallax stay off; the rest is kept.
 * - `gyro`: whether hero elements may follow the gyroscope. Off when either of the above holds.
 */
export type MotionPolicy = { reduced: boolean; lowRam: boolean; gyro: boolean };

const LOW_RAM_BELOW_BYTES = 3 * 1024 ** 3;

/**
 * A phone that does not report its memory is treated as low on RAM: losing glow and parallax
 * costs less than a janky first screen.
 */
function isLowRam(totalMemory: number | null): boolean {
  return totalMemory === null || totalMemory < LOW_RAM_BELOW_BYTES;
}

export function useMotionPolicy(): MotionPolicy {
  const reduced = useReducedMotion();
  const lowRam = isLowRam(Device.totalMemory);
  return { reduced, lowRam, gyro: !reduced && !lowRam };
}
