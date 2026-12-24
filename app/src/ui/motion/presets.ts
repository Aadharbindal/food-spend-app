/**
 * Reanimated configs built from the motion tokens, plus the two progress hooks every visual
 * uses: `useEntrance` (0 to 1 once, on mount) and `useLoop` (0 to 1 over and over).
 *
 * Both read `useMotionPolicy()`: with Reduce motion on they never animate. An entrance starts
 * at its end state (1) and a loop holds still, so a still screen shows the finished picture.
 */
import { useEffect } from 'react';
import {
  cancelAnimation,
  Easing,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
  type SharedValue,
  type WithSpringConfig,
  type WithTimingConfig,
} from 'react-native-reanimated';

import { tokens } from '../tokens';
import { useMotionPolicy } from './useMotionPolicy';

type Motion = typeof tokens.motion;
export type DurationToken = keyof Motion['duration'];
export type LoopToken = keyof Motion['loop'];
export type CurveToken = keyof Motion['easing'];

/** A timing config for a duration token on one of the token curves. */
export function timing(duration: DurationToken, curve: CurveToken = 'standard'): WithTimingConfig {
  const [x1, y1, x2, y2] = tokens.motion.easing[curve];
  return { duration: tokens.motion.duration[duration], easing: Easing.bezier(x1, y1, x2, y2) };
}

/** A spring config from the tokens. */
export function spring(name: keyof Motion['spring']): WithSpringConfig {
  return { ...tokens.motion.spring[name] };
}

/**
 * Progress from 0 to 1, once, when the component mounts: after `delay` ms, over the duration
 * token, on the token curve. With Reduce motion on it is 1 from the first frame.
 */
export function useEntrance(
  duration: DurationToken,
  { delay = 0, curve = 'standard' }: { delay?: number; curve?: CurveToken } = {},
): SharedValue<number> {
  const { reduced } = useMotionPolicy();
  const progress = useSharedValue(reduced ? 1 : 0);
  useEffect(() => {
    cancelAnimation(progress);
    if (reduced) {
      progress.value = 1;
      return;
    }
    progress.value = withDelay(delay, withTiming(1, timing(duration, curve)));
  }, [reduced, delay, duration, curve, progress]);
  return progress;
}

/**
 * Progress from 0 to 1 repeating forever, one cycle per loop token, starting after `delay` ms.
 * `mirror` runs it back from 1 to 0 on every other cycle, eased (a bob or a breath); otherwise it
 * is linear (a turn). With Reduce motion on, or when `enabled` is false, it holds at `still`.
 */
export function useLoop(
  loop: LoopToken,
  {
    delay = 0,
    mirror = false,
    still = 0,
    enabled = true,
  }: { delay?: number; mirror?: boolean; still?: number; enabled?: boolean } = {},
): SharedValue<number> {
  const { reduced } = useMotionPolicy();
  const running = enabled && !reduced;
  const progress = useSharedValue(running ? 0 : still);
  useEffect(() => {
    cancelAnimation(progress);
    if (!running) {
      progress.value = still;
      return;
    }
    progress.value = 0;
    progress.value = withDelay(
      delay,
      withRepeat(
        withTiming(1, {
          duration: tokens.motion.loop[loop],
          easing: mirror ? Easing.inOut(Easing.sin) : Easing.linear,
        }),
        -1,
        mirror,
      ),
    );
    return () => cancelAnimation(progress);
  }, [running, still, delay, loop, mirror, progress]);
  return progress;
}
