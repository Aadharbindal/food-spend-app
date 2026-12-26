import { CloudOff } from 'lucide-react-native';
import type { ReactNode } from 'react';

import { errorCopy, toApiError, type ErrorCode } from '@/lib/errors';
import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';

export type LoadFailedProps = {
  title: string;
  error: Error;
  /** A new try is running. */
  busy: boolean;
  onRetry: () => void;
  /** The lesser way out. */
  other?: { label: string; onPress: () => void };
  /** More to say, under the message. */
  children?: ReactNode;
};

/** Failures with nothing for the user to put right. */
const OUR_FAULT: readonly ErrorCode[] = ['internal_error', 'unexpected'];

/** Nothing to show, because it could not be read. */
export function LoadFailed({ title, error, busy, onRetry, other, children }: LoadFailedProps) {
  const cause = toApiError(error);
  const why = OUR_FAULT.includes(cause.code)
    ? 'Something went wrong on our side.'
    : errorCopy(cause).body;
  return (
    <StateScreen
      art={<Icon icon={CloudOff} size="hero" color="muted" />}
      title={title}
      body={`${why} Your data is safe.`}
      footer={
        <>
          <Button kind="primary" label="Try again" loading={busy} onPress={onRetry} />
          {other && <TextLink {...other} />}
        </>
      }
    >
      {children}
    </StateScreen>
  );
}
