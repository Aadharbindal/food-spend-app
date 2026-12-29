import {
  ImageShader,
  LinearGradient,
  Rect,
  Shader,
  Skia,
  useTypeface,
  vec,
  type SkImage,
  type SkTypeface,
} from '@shopify/react-native-skia';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { PixelRatio, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import Animated, { useDerivedValue, useSharedValue } from 'react-native-reanimated';

import { DensityCanvas } from '../DensityCanvas';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { airAt, drawnTo } from './curtainMotion';
import { lightAt, type Daylight } from './daylight';
import { curtainEffect, unitRgba } from './shaders';

const { curtain } = tokens.size;
const { opens, leaves, lag } = tokens.motion.curtain;
const { paper, rail } = tokens.color;
/** Any moment after it is drawn: what it looks like without motion. */
const HANGING = opens * 2;

export type SlipCurtainProps = {
  /** What it can say, one at a time; at least one. */
  slips: readonly { title: string; detail: string }[];
  light: Daylight;
};

/** How much longer it hangs with larger text. */
export function useCurtainGrowth(): number {
  const larger = Math.min(useWindowDimensions().fontScale, tokens.font.maxScale.tile) - 1;
  return Math.max(0, larger) * curtain.larger;
}

/**
 * A slip of paper across the whole screen, on a rail over the plate: it is drawn from the side like
 * a curtain and then moves in the air. A tap pushes it aside, and the next one comes.
 */
export function SlipCurtain({ slips, light }: SlipCurtainProps) {
  const [{ width }, onLayout] = useLayoutSize();
  const { reduced } = useMotionPolicy();
  const { ref, seconds } = useVisualClock(HANGING);
  const [turn, setTurn] = useState(0);
  /** When (on the clock) this slip began to be drawn, and to be pushed aside. */
  const from = useSharedValue(0);
  const leaving = useSharedValue<number | null>(null);
  const next = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(next.current), []);

  const grown = useCurtainGrowth();
  const slip = slips[turn % slips.length];
  const words = useWords(slip, width, grown);

  const change = useCallback(() => {
    if (reduced) {
      setTurn((now) => now + 1);
      return;
    }
    if (next.current !== undefined) return;
    leaving.set(seconds.get());
    next.current = setTimeout(
      () => {
        next.current = undefined;
        setTurn((now) => now + 1);
        from.set(seconds.get());
        leaving.set(null);
      },
      (leaves + lag) * 1000,
    );
  }, [reduced, leaving, from, seconds]);

  const radius = Math.min(tokens.size.budgetPlate.most, width) / 2;
  const middle = curtain.shows + grown + radius;
  const still = useMemo(() => {
    const at = lightAt(light, radius);
    return {
      size: [width, curtain.long + grown],
      light: [width / 2 + at.x, middle + at.y],
      near: unitRgba(light.near).slice(0, 3),
      far: unitRgba(light.far).slice(0, 3),
      plate: [width / 2, middle, radius],
    };
  }, [light, width, grown, radius, middle]);
  const uniforms = useDerivedValue(() => {
    const t = seconds.value;
    const since = t - from.value;
    const left = leaving.value === null ? null : t - leaving.value;
    return {
      ...still,
      open: [drawnTo(since, left), drawnTo(since, left, lag)],
      t,
      air: airAt(t, since),
    };
  });

  if (slip === undefined) return null;
  const only = slips.length === 1;
  const room = curtain.room + grown;
  return (
    <Pressable
      testID="slip"
      onLayout={onLayout}
      onPress={change}
      disabled={only}
      accessibilityRole={only ? 'text' : 'button'}
      accessibilityLabel={`${slip.title}. ${slip.detail}`}
      accessibilityHint={only ? undefined : 'Shows the next one'}
      accessibilityLiveRegion="polite"
      style={{ height: curtain.shows + grown }}
    >
      <Animated.View ref={ref} style={[styles.room, { height: room }]} pointerEvents="none">
        {width > 0 && words && (
          <DensityCanvas style={StyleSheet.absoluteFill}>
            <Rect x={0} y={0} width={width} height={room}>
              <Shader source={curtainEffect} uniforms={uniforms}>
                <ImageShader image={words} fit="fill" rect={{ x: 0, y: 0, width, height: room }} />
              </Shader>
            </Rect>
            <Rect x={0} y={0} width={width} height={curtain.rail}>
              <LinearGradient start={vec(0, 0)} end={vec(0, curtain.rail)} colors={[...rail]} />
            </Rect>
          </DensityCanvas>
        )}
      </Animated.View>
    </Pressable>
  );
}

/** The words as a picture over all of the slip, for the shader to move with the paper. */
function useWords(
  slip: SlipCurtainProps['slips'][number] | undefined,
  width: number,
  grown: number,
) {
  const bold = useTypeface(require('../../../assets/fonts/Geist-Bold.ttf'));
  const semibold = useTypeface(require('../../../assets/fonts/Geist-SemiBold.ttf'));
  const { title, detail } = slip ?? {};
  return useMemo(() => {
    if (!bold || !semibold || width === 0 || title === undefined || detail === undefined)
      return null;
    return drawWords({ title, detail }, { bold, semibold }, width, grown);
  }, [bold, semibold, title, detail, width, grown]);
}

function drawWords(
  { title, detail }: SlipCurtainProps['slips'][number],
  { bold, semibold }: { bold: SkTypeface; semibold: SkTypeface },
  width: number,
  grown: number,
): SkImage | null {
  const density = PixelRatio.get();
  const surface = Skia.Surface.Make(
    Math.ceil(width * density),
    Math.ceil((curtain.room + grown) * density),
  );
  if (!surface) return null;
  const canvas = surface.getCanvas();
  canvas.scale(density, density);
  const scale = 1 + grown / curtain.larger;
  const lines = [
    { text: title, face: bold, ...curtain.title, color: paper.ink },
    { text: detail, face: semibold, ...curtain.detail, color: paper.phoneRim },
  ];
  for (const { text, face, fontSize, line, color } of lines) {
    const paint = Skia.Paint();
    paint.setAntiAlias(true);
    paint.setColor(Skia.Color(color));
    // The larger text's lines are further apart; the space over them stays.
    const lower = (line - curtain.title.line + curtain.title.fontSize) * (scale - 1);
    const { font, glyphs, at } = fitting(text, face, fontSize * scale, width - 2 * curtain.side);
    canvas.drawGlyphs(glyphs, at, curtain.side, line + lower, font, paint);
  }
  const image = surface.makeImageSnapshot();
  surface.dispose();
  return image;
}

/** The text on one line, set as tight as the app's titles: at this size, or smaller to fit. */
function fitting(text: string, face: SkTypeface, size: number, room: number) {
  const set = (fontSize: number) => {
    const font = Skia.Font(face, fontSize);
    // Without these every letter is moved to a whole pixel, and the gaps come out uneven.
    font.setSubpixel(true);
    font.setLinearMetrics(true);
    const glyphs = font.getGlyphIDs(text);
    let end = 0;
    const at = font.getGlyphWidths(glyphs).map((wide) => {
      const x = end;
      end += wide + fontSize * curtain.tight;
      return vec(x, 0);
    });
    return { font, glyphs, at, end };
  };
  const asked = set(size);
  return asked.end <= room ? asked : set((size * room) / asked.end);
}

const styles = StyleSheet.create({
  /** It hangs on behind the plate, which lies on it. */
  room: { position: 'absolute', top: 0, left: 0, right: 0 },
});
