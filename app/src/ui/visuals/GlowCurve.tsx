import { BlurMask, Group, LinearGradient, Path, vec } from '@shopify/react-native-skia';
import { useDerivedValue } from 'react-native-reanimated';

import { useEntrance } from '../motion/presets';
import { useMotionPolicy } from '../motion/useMotionPolicy';
import { alpha, tokens } from '../tokens';
import type { ChartBox } from './geometry';

const { chart } = tokens.size;
const { emerald } = tokens.color;

/** The glowing curve and the fill under it, drawn from left to right. */
export function GlowCurve({ line, area, box }: { line: string; area: string; box: ChartBox }) {
  const { width, height, top, base } = box;
  const { lowRam } = useMotionPolicy();
  const drawn = useEntrance('draw');
  const clip = useDerivedValue(() => ({
    x: 0,
    y: 0,
    // Past the last month at the end, so its rounded cap and glow are whole.
    width: drawn.value >= 1 ? width : chart.padX + (width - chart.padX * 2) * drawn.value,
    height,
  }));
  const stroke = { path: line, style: 'stroke', strokeCap: 'round' } as const;
  return (
    <Group clip={clip}>
      <Path path={area}>
        <LinearGradient
          start={vec(0, top)}
          end={vec(0, base)}
          colors={[alpha(emerald, 0.4), alpha(emerald, 0.11), alpha(emerald, 0)]}
          positions={[0, 0.55, 1]}
        />
      </Path>
      {!lowRam && (
        <Path {...stroke} strokeWidth={chart.line} color={alpha(emerald, 0.8)}>
          <BlurMask blur={chart.glow} style="normal" />
        </Path>
      )}
      <Path {...stroke} strokeWidth={chart.line} color={emerald} />
      <Path {...stroke} strokeWidth={tokens.size.hairline} color={tokens.color.chart.core} />
    </Group>
  );
}
