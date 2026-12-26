/**
 * The clock behind every live visual: seconds of running time, for shaders and worklets to read.
 *
 * It stands still, so nothing redraws, whenever the visual cannot be seen: its screen is not
 * focused, the app is in the background or still behind its opening film, or the view is scrolled out of the window. With Reduce
 * motion on it never runs and holds `still`, the moment that shows the finished picture.
 */
import { useIsFocused } from 'expo-router';
import { useEffect, useState } from 'react';
import { AppState, useWindowDimensions, type View } from 'react-native';
import {
  measure,
  useAnimatedRef,
  useFrameCallback,
  useSharedValue,
  type AnimatedRef,
  type SharedValue,
} from 'react-native-reanimated';

import { tokens } from '../tokens';
import { useCovered } from './curtain';
import { useMotionPolicy } from './useMotionPolicy';

/** Whether the app is in front of the user. */
function useForeground(): boolean {
  const [foreground, setForeground] = useState(AppState.currentState !== 'background');
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) =>
      setForeground(state === 'active'),
    );
    return () => subscription.remove();
  }, []);
  return foreground;
}

export type VisualClock = {
  /** Put this on the view the visual draws in. */
  ref: AnimatedRef<View>;
  /** Running time in seconds, or `still`. */
  seconds: SharedValue<number>;
  /** Whether the visual may move at all: focused, in front, uncovered, and motion allowed. */
  running: boolean;
  /** Whether it can be seen right now: `running`, and not scrolled out of the window. */
  visible: SharedValue<boolean>;
};

export function useVisualClock(still = 0): VisualClock {
  const { reduced, lowRam } = useMotionPolicy();
  const focused = useIsFocused();
  const foreground = useForeground();
  const covered = useCovered();
  const { height } = useWindowDimensions();
  const running = focused && foreground && !covered && !reduced;

  const ref = useAnimatedRef<View>();
  const seconds = useSharedValue(reduced ? still : 0);
  const visible = useSharedValue(running);
  const sinceDraw = useSharedValue(0);
  const sinceLook = useSharedValue(Infinity);

  useEffect(() => {
    // Look where the view is on the first frame after every (re)start.
    if (running) sinceLook.set(Infinity);
    else visible.set(false);
    if (reduced) seconds.set(still);
  }, [running, reduced, still, seconds, visible, sinceLook]);

  const { frame, frameLowRam, look, longestStep } = tokens.motion.clock;
  const shortestStep = lowRam ? frameLowRam : frame;
  const callback = useFrameCallback(({ timeSincePreviousFrame }) => {
    const passed = timeSincePreviousFrame ?? 0;
    sinceLook.set(sinceLook.get() + passed);
    if (sinceLook.get() >= look) {
      sinceLook.set(0);
      const box = measure(ref);
      visible.set(box === null || (box.pageY < height && box.pageY + box.height > 0));
    }
    if (!visible.get()) return;
    // A fast screen gains nothing from drawing slow water at every refresh.
    sinceDraw.set(sinceDraw.get() + passed);
    if (sinceDraw.get() < shortestStep) return;
    seconds.set(seconds.get() + Math.min(sinceDraw.get(), longestStep) / 1000);
    sinceDraw.set(0);
  }, false);

  useEffect(() => {
    callback.setActive(running);
    return () => callback.setActive(false);
  }, [callback, running]);

  return { ref, seconds, running, visible };
}
