import {
  Picture,
  createPicture,
  useImage,
  useTypeface,
  type SkImage,
} from '@shopify/react-native-skia';
import { useEffect, useMemo } from 'react';
import { StyleSheet } from 'react-native';
import Animated, { useDerivedValue, useSharedValue, withTiming } from 'react-native-reanimated';

import { dishImage, type DishCategory } from '@/lib/dishes';

import { DensityCanvas } from '../DensityCanvas';
import { timing } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { useVisualClock } from '../motion/useVisualClock';
import { tokens } from '../tokens';
import { useLayoutSize } from '../useLayoutSize';
import { drawPaperAtlas, type PaperPicture } from './paperAtlas';
import {
  guideEnd,
  guideSeconds,
  redactShare,
  sheetsGone,
  type PaperMoment,
  type PaperScene,
} from './paperScenes';
import { StageEnd } from './StageEnd';
import { usePaperPlayer } from './usePaperPlayer';

export type InvoicePaperProps = {
  /**
   * - `redact` (consent): an invoice whose personal lines get blacked out.
   * - `stack` (sign in): three invoices floating.
   * - `guide` (how to get invoices): the invoice comes out of a plain phone.
   * - `drop` (upload): a pile that drops one sheet per file.
   */
  scene: PaperScene;
  /** `guide`: the step to play (0 to 2), then hold. Without it all three loop. */
  step?: number;
  /**
   * `redact`: how much is blacked out, 0 to 1. `drop`: how many sheets have dropped. Changes are
   * animated. Without it the scene loops by itself.
   */
  progress?: number;
  /** `drop`: how many files, so how many sheets the pile starts with. Without it the pile never runs out. */
  sheets?: number;
};

const LABEL: Record<PaperScene, string> = {
  redact: 'A sample invoice. Its name, address and phone number are blacked out.',
  stack: 'Three sample invoices.',
  guide: 'A phone with a list of orders. The invoice of one order comes out of it.',
  drop: 'A pile of sample invoices, going in one at a time.',
};
/** The moments (seconds) the still pictures under Reduce motion show. */
const STILL = { guideStep: 1, dropped: 2.62 };
const EMPTY = createPicture(() => undefined);

/** A bundled dish photo as Skia takes it: Metro turns every bundled image into a number. */
function photoSource(category: DishCategory): number {
  return dishImage(category) as number;
}

/** The four small dish photos on the phone's list of orders. */
function usePhonePhotos(): SkImage[] | null {
  const photos = [
    useImage(photoSource('paneer_curry')),
    useImage(photoSource('samosa')),
    useImage(photoSource('coffee_cold')),
    useImage(photoSource('naan')),
  ].filter((photo) => photo !== null);
  return photos.length === 4 ? photos : null;
}

function usePaperPicture(scene: PaperScene): PaperPicture | null {
  const medium = useTypeface(require('../../../assets/fonts/Geist-Medium.ttf'));
  const bold = useTypeface(require('../../../assets/fonts/Geist-Bold.ttf'));
  const photos = usePhonePhotos();
  const ready = medium !== null && bold !== null && (scene !== 'guide' || photos !== null);
  // Never disposed by hand: the UI thread may still be drawing it when the screen closes.
  return useMemo(
    () => (ready ? drawPaperAtlas(scene, { medium, bold }, photos ?? []) : null),
    // The photos array is new on every render; `ready` says when its content is there.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ready, scene],
  );
}

/**
 * A lit, bending 3D paper invoice (spec 5.2), drawn live from one picture and a mesh. It shows
 * invented sample data only, never the user's. It fills the stage it gets, in its middle, and is never
 * cut off; only the sheets of `drop` leave it, through its soft lower end.
 */
export function InvoicePaper({ scene, step, progress, sheets = Infinity }: InvoicePaperProps) {
  const { reduced } = useMotionPolicy();
  const [{ width, height }, onLayout] = useLayoutSize();
  const { ref, seconds } = useVisualClock();
  const picture = usePaperPicture(scene);
  const { grow, ...size } = tokens.size.paper[scene];
  // Zoom goes by the stage's height; in a tall stage the width is what the papers must fit.
  const zoom = height > 0 ? (size.zoom * Math.min(height, width * grow)) / height : size.zoom;

  // Where a driven scene has got to, following `progress` smoothly.
  const driven = useSharedValue(progress ?? 0);
  useEffect(() => {
    if (progress === undefined) return;
    driven.value = reduced ? progress : withTiming(progress, timing('slow'));
  }, [progress, reduced, driven]);
  // The clock's reading when the current guide step began.
  const stepStart = useSharedValue(0);
  useEffect(() => {
    stepStart.value = seconds.value;
  }, [step, stepStart, seconds]);

  const moment = useDerivedValue<PaperMoment>(() => {
    const now = seconds.value;
    const loops = progress === undefined;
    let at = 0;
    if (scene === 'redact') {
      at = !loops ? driven.value : reduced ? 1 : redactShare(now);
    } else if (scene === 'guide') {
      at = reduced
        ? guideEnd(step ?? STILL.guideStep)
        : guideSeconds(step, now - (step === undefined ? 0 : stepStart.value));
    } else if (scene === 'drop') {
      at = !loops ? driven.value : reduced ? STILL.dropped : sheetsGone(now);
    }
    return { at, seconds: now, total: sheets };
  });
  const drawn = usePaperPlayer(scene, picture, { width, height, zoom }, moment);
  // Skia takes no null: an empty picture stands in until the first one is drawn.
  const frame = useDerivedValue(() => drawn.value ?? EMPTY);

  return (
    <Animated.View
      ref={ref}
      testID={`invoice-paper-${scene}`}
      accessible
      accessibilityRole="image"
      accessibilityLabel={LABEL[scene]}
      style={[styles.stage, { height: size.height }]}
      onLayout={onLayout}
    >
      <DensityCanvas style={StyleSheet.absoluteFill}>
        <Picture picture={frame} />
        {scene === 'drop' && width > 0 && <StageEnd width={width} height={height} />}
      </DensityCanvas>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  stage: { flexGrow: 1, flexShrink: 1 },
});
