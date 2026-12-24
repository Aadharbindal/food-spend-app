/**
 * A hero element's tilt from the gyroscope (spec 7.7): the phone's turn rate is integrated into
 * an angle that eases back to level, clamped to the parallax token (±8°). Runs only when the
 * motion policy allows the gyroscope (Reduce motion off and 3 GiB of RAM or more).
 */
import { Gyroscope } from 'expo-sensors';
import { useEffect } from 'react';
import { useSharedValue, type SharedValue } from 'react-native-reanimated';

import { tokens } from '../tokens';
import { useMotionPolicy } from './useMotionPolicy';

/** Sensor updates per second the tilt follows. */
const UPDATE_INTERVAL_MS = 1000 / 30;
/** The share of the tilt kept on each update: the element drifts back to level when still. */
const SETTLE = 0.92;
const DEGREES_PER_RADIAN = 180 / Math.PI;

/**
 * The next tilt (degrees) after `seconds` at `rateRadPerS`: the current tilt eased towards level,
 * plus the turn, clamped to ±maxTiltDeg.
 */
export function nextTilt(currentDeg: number, rateRadPerS: number, seconds: number): number {
  const max = tokens.motion.parallax.maxTiltDeg;
  const next = currentDeg * SETTLE + rateRadPerS * seconds * DEGREES_PER_RADIAN;
  return Math.max(-max, Math.min(max, next));
}

export type GyroTilt = { tiltX: SharedValue<number>; tiltY: SharedValue<number> };

/** Tilt in degrees around the X and Y axes; both stay 0 when `enabled` or the policy says no. */
export function useGyroTilt(enabled = true): GyroTilt {
  const { gyro } = useMotionPolicy();
  const active = enabled && gyro;
  const tiltX = useSharedValue(0);
  const tiltY = useSharedValue(0);

  useEffect(() => {
    tiltX.value = 0;
    tiltY.value = 0;
    if (!active) return;
    const seconds = UPDATE_INTERVAL_MS / 1000;
    Gyroscope.setUpdateInterval(UPDATE_INTERVAL_MS);
    const subscription = Gyroscope.addListener(({ x, y }) => {
      tiltX.value = nextTilt(tiltX.value, x, seconds);
      tiltY.value = nextTilt(tiltY.value, y, seconds);
    });
    return () => subscription.remove();
  }, [active, tiltX, tiltY]);

  return { tiltX, tiltY };
}
