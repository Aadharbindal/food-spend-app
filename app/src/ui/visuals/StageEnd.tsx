import { LinearGradient, Rect, vec } from '@shopify/react-native-skia';

import { alpha, tokens } from '../tokens';

/** Slow at both ends, so that neither end of the fade can be seen as a line. */
const SOFT = [0, 0.16, 0.5, 0.84, 1].map((share) => alpha(tokens.color.ink, share));

/**
 * The soft lower end of a stage, for the drawings that go on past it: they sink into the screen's
 * ink instead of being cut off. Goes last inside the stage's canvas, with the stage's own size.
 * `scale`: that of the drawing in it.
 */
export function StageEnd({
  width,
  height,
  scale = 1,
}: {
  width: number;
  height: number;
  scale?: number;
}) {
  const from = height - Math.min(tokens.size.stageEnd * scale, height / 2);
  return (
    // Past the edge: on a fraction of a pixel the last row would shine through.
    <Rect x={0} y={from} width={width} height={height - from + 1}>
      <LinearGradient start={vec(0, from)} end={vec(0, height)} colors={SOFT} />
    </Rect>
  );
}
