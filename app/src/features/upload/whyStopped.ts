import { describeError } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import type { QueueState } from '@/lib/uploadQueue';

export type Stop = {
  kind: 'paused' | 'offline' | 'server' | 'other';
  why: string;
  /** What happens next; empty when `why` says it. */
  next: string;
};

/** The server fails, rather than the connection or one file. */
export const isServerDown = ({ stoppedBy }: QueueState): boolean =>
  stoppedBy !== null && stoppedBy.status >= 500;

/** Why nothing is being sent just now, and when it goes on; null when nothing is in the way. */
export function whyStopped(queue: QueueState): Stop | null {
  const { pausedUntil, stoppedBy } = queue;
  if (pausedUntil !== null) {
    return {
      kind: 'paused',
      why: `Paused until ${formatDate(pausedUntil.toISOString(), 'minute')}.`,
      next: 'Uploads go on by themselves after that.',
    };
  }
  if (stoppedBy === null) return null;
  if (stoppedBy.code === 'network') {
    return {
      kind: 'offline',
      why: 'Can’t reach Spendish.',
      next: 'Uploads go on when the connection is back.',
    };
  }
  if (isServerDown(queue)) {
    return { kind: 'server', why: 'Our server isn’t answering.', next: 'Your files are kept.' };
  }
  return { kind: 'other', why: describeError(stoppedBy), next: '' };
}
