/**
 * Reanimated configs built from the motion tokens, plus the two progress hooks every visual
 * uses: `useEntrance` (0 to 1 once, on mount) and `useLoop` (0 to 1 over and over).
 *
 * Both read `useMotionPolicy()`: with Reduce motion on they never animate. An entrance starts
 * at its end state (1) and a loop holds still, so a still screen shows the finished picture.
 */
import { useEffect, useMemo } from 'react';
import {
  cancelAnimation,
  Easing,
  LinearTransition,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
  type SharedValue,
  type WithSpringConfig,
  type WithTimingConfig,
} from 'react-native-reanimated';

import { tokens } from '../tokens';
import { useCovered } from './curtain';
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
 * Progress from 0 to 1, once, when the component mounts (behind the opening film: as the film
 * makes way): after `delay` ms, over the duration
 * token, on the token curve. With Reduce motion on it is 1 from the first frame.
 */
export function useEntrance(
  duration: DurationToken,
  { delay = 0, curve = 'standard' }: { delay?: number; curve?: CurveToken } = {},
): SharedValue<number> {
  const { reduced } = useMotionPolicy();
  const covered = useCovered();
  const progress = useSharedValue(reduced ? 1 : 0);
  useEffect(() => {
    cancelAnimation(progress);
    if (reduced) {
      progress.value = 1;
      return;
    }
    if (covered) return;
    progress.value = withDelay(delay, withTiming(1, timing(duration, curve)));
  }, [reduced, covered, delay, duration, curve, progress]);
  return progress;
}

/**
 * For a view's `layout`: it glides to its new place when the layout changes, e.g. as the keyboard
 * opens. With Reduce motion on it is there at once.
 */
export function useGlide(): LinearTransition | undefined {
  const { reduced } = useMotionPolicy();
  return useMemo(() => {
    if (reduced) return undefined;
    const { duration, easing } = tokens.motion;
    const [x1, y1, x2, y2] = easing.standard;
    return LinearTransition.duration(duration.fast).easing(Easing.bezier(x1, y1, x2, y2));
  }, [reduced]);
}

/**
 * Progress from 0 to 1 repeating forever at an even pace, one cycle per loop token. With Reduce
 * motion on it holds at `still`.
 */
export function useLoop(
  loop: LoopToken,
  { still = 0 }: { still?: number } = {},
): SharedValue<number> {
  const { reduced } = useMotionPolicy();
  const progress = useSharedValue(reduced ? still : 0);
  useEffect(() => {
    cancelAnimation(progress);
    if (reduced) {
      progress.value = still;
      return;
    }
    progress.value = 0;
    const cycle = { duration: tokens.motion.loop[loop], easing: Easing.linear };
    progress.value = withRepeat(withTiming(1, cycle), -1);
    return () => cancelAnimation(progress);
  }, [reduced, still, loop, progress]);
  return progress;
}
