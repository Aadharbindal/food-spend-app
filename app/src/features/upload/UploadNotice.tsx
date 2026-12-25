import { Clock, CloudOff, WifiOff } from 'lucide-react-native';

import { describeError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import type { QueueState } from '@/lib/uploadQueue';
import { Banner } from '@/ui/primitives/Banner';

import { isServerDown } from './uploadText';

/** Why nothing is being sent just now, and when it goes on. */
export function UploadNotice(queue: QueueState) {
  const { pausedUntil, stoppedBy } = queue;
  if (pausedUntil !== null) {
    const until = formatDate(pausedUntil.toISOString(), 'minute');
    return (
      <Banner
        icon={Clock}
        message={`Paused until ${until}. Uploads go on by themselves after that.`}
      />
    );
  }
  if (stoppedBy === null) return null;
  if (stoppedBy.code === 'network') {
    return (
      <Banner
        icon={WifiOff}
        message="Can’t reach Thaali. Uploads go on when the connection is back."
      />
    );
  }
  if (isServerDown(queue)) {
    return <Banner icon={CloudOff} message="Our server isn’t answering. Your files are kept." />;
  }
  return <Banner tone="fee" message={describeError(stoppedBy)} />;
}
