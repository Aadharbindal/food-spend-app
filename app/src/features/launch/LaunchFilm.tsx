import { Fill, ImageShader, Shader } from '@shopify/react-native-skia';
import * as SplashScreen from 'expo-splash-screen';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useDerivedValue,
  useSharedValue,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import { DensityCanvas } from '@/ui/DensityCanvas';
import { CurtainContext } from '@/ui/motion/curtain';
import { useMotionPolicy } from '@/ui/motion/useMotionPolicy';
import { tokens } from '@/ui/tokens';
import { filmPosition, handOver, launchScene } from '@/ui/visuals/launchMotion';
import { launchEffect, unitRgba } from '@/ui/visuals/shaders';
import { useFramePlayer, type FrameSource, type PackState } from '@/ui/visuals/useFramePlayer';

const SOURCE: FrameSource = {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- how Metro bundles a file
  pack: require('../../../assets/visuals/launch.frames'),
  still: require('../../../assets/visuals/launch-still.webp'),
  stillFrame: 0,
  width: 720,
  height: 720,
};
const motion = tokens.motion.launch;
const BACKGROUND = unitRgba(tokens.color.ink);
const LIGHT = unitRgba(tokens.color.emerald);

/** Once per run of the app: coming back to it is quicker without. */
export const launch = { filmShown: false };

/** What a film that waits for its frames becomes: `late` when they come too late or not at all. */
type Start = 'waiting' | 'playing' | 'late';

/**
 * Whether the film plays, decided once. The splash screen shows its first frame, so nobody sees
 * the wait; but it must not be long, least of all for an app that is ready.
 */
function useStart(pack: PackState, ready: boolean): Start {
  const [start, setStart] = useState<Start>('waiting');
  if (start === 'waiting' && pack !== 'loading') setStart(pack === 'ready' ? 'playing' : 'late');
  const waiting = start === 'waiting';
  useEffect(() => {
    if (!waiting) return;
    const giveUp = () => setStart((now) => (now === 'waiting' ? 'late' : now));
    // Counted afresh once the app is ready: that wait is the shorter one.
    const timer = setTimeout(giveUp, ready ? motion.readyPatience : motion.patience);
    return () => clearTimeout(timer);
  }, [waiting, ready]);
  return start;
}

/**
 * Whether the app's first screen is there to be seen: an app that is `ready` only begins to build
 * it, and making way before that would show an empty window. Built once JavaScript is idle again.
 */
function useBuilt(ready: boolean): boolean {
  const [built, setBuilt] = useState(false);
  useEffect(() => {
    if (!ready) return;
    const idle = requestIdleCallback(() => setBuilt(true), { timeout: motion.buildPatience });
    return () => cancelIdleCallback(idle);
  }, [ready]);
  return built;
}

/** The film itself, over the whole window. A touch ends it. */
function Film({
  ready,
  leave,
  onUncover,
  onDone,
}: {
  ready: boolean;
  leave: SharedValue<number>;
  /** The app can be seen under it. */
  onUncover: () => void;
  onDone: () => void;
}) {
  const { width } = useWindowDimensions();
  const elapsed = useSharedValue(0);
  const position = useDerivedValue(() => filmPosition(elapsed.value));
  const { sheet, pack } = useFramePlayer(SOURCE, position, true);
  const start = useStart(pack, ready);
  const built = useBuilt(ready);
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    if (start === 'late') onDone();
    if (start !== 'playing') return;
    SplashScreen.setOptions({ duration: motion.splash });
    SplashScreen.hide();
    // Its light goes on as it makes way.
    const whole = motion.ends + motion.leaves;
    elapsed.set(withTiming(whole, { duration: whole, easing: Easing.linear }));
    const timer = setTimeout(() => setEnded(true), motion.ends);
    return () => clearTimeout(timer);
  }, [start, elapsed, onDone]);

  // An app that has nothing to show yet is waited for on the finished logo.
  useEffect(() => {
    if (!ended || !built) return;
    const timer = setTimeout(onUncover, motion.leaves * motion.uncovers);
    const easing = Easing.linear;
    leave.set(
      withTiming(1, { duration: motion.leaves, easing }, (finished) => {
        if (finished) scheduleOnRN(onDone);
      }),
    );
    return () => clearTimeout(timer);
  }, [ended, built, leave, onUncover, onDone]);

  const scene = useDerivedValue(() => ({
    ...launchScene(elapsed.value, leave.value, width),
    size: [SOURCE.width, SOURCE.height],
    bg: BACKGROUND,
    light: LIGHT,
  }));
  const opacity = useAnimatedStyle(() => ({ opacity: handOver(leave.value).film }));
  return (
    <Animated.View
      testID="launch-film"
      style={[StyleSheet.absoluteFill, styles.film, opacity]}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Pressable testID="launch-skip" style={styles.film} onPress={() => setEnded(true)}>
        <DensityCanvas style={styles.stage} pointerEvents="none">
          <Fill>
            <Shader source={launchEffect} uniforms={scene}>
              <ImageShader image={sheet} />
            </Shader>
          </Fill>
        </DensityCanvas>
      </Pressable>
    </Animated.View>
  );
}

/**
 * What the app opens with: the plate of the splash screen turns, is cut and becomes the logo's S,
 * while the app gets ready under it. It never keeps a ready app waiting for long: without its
 * frames, with Reduce motion or on a phone low on RAM the app opens straight from the splash
 * screen, which goes as soon as the app is `ready`.
 */
export function LaunchFilm({ ready, children }: { ready: boolean; children: ReactNode }) {
  const { reduced, lowRam } = useMotionPolicy();
  const [film, setFilm] = useState(() => !launch.filmShown && !reduced && !lowRam);
  const [covered, setCovered] = useState(film);
  const uncover = useCallback(() => setCovered(false), []);
  const end = useCallback(() => {
    setCovered(false);
    setFilm(false);
  }, []);
  const leave = useSharedValue(film ? 0 : 1);

  useEffect(() => {
    launch.filmShown = true;
  }, []);
  useEffect(() => {
    if (film) return;
    leave.set(1);
    if (ready) SplashScreen.hide();
  }, [film, ready, leave]);

  const app = useAnimatedStyle(() => ({ transform: [{ scale: handOver(leave.value).app }] }));
  return (
    <>
      <Animated.View style={[styles.app, app]}>
        <CurtainContext value={covered}>{children}</CurtainContext>
      </Animated.View>
      {film && <Film ready={ready} leave={leave} onUncover={uncover} onDone={end} />}
    </>
  );
}

const styles = StyleSheet.create({
  app: { flex: 1, backgroundColor: tokens.color.ink },
  film: { flex: 1, justifyContent: 'center', backgroundColor: tokens.color.ink },
  stage: { height: tokens.size.launch.stage },
});
