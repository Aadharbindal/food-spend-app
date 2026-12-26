import { Clock, CloudOff, WifiOff } from 'lucide-react-native';

import type { QueueState } from '@/lib/uploadQueue';
import { Banner, type BannerProps } from '@/ui/primitives/Banner';

import { whyStopped, type Stop } from './whyStopped';

const LOOK: Record<Stop['kind'], Pick<BannerProps, 'icon' | 'tone'>> = {
  paused: { icon: Clock },
  offline: { icon: WifiOff },
  server: { icon: CloudOff },
  other: { tone: 'fee' },
};

/** Why nothing is being sent just now, and when it goes on. */
export function UploadNotice(queue: QueueState) {
  const stop = whyStopped(queue);
  if (stop === null) return null;
  return <Banner {...LOOK[stop.kind]} message={`${stop.why} ${stop.next}`.trim()} />;
}
