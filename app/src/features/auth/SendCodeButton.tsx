import { Button } from '@/ui/primitives/Button';

import type { EmailStepState } from './useEmailStep';

/** Sends the code to the address typed above it. */
export function SendCodeButton({ step }: { step: EmailStepState }) {
  const { busy } = step;
  return (
    <Button
      kind="primary"
      label={busy === 'email' ? 'Sending code' : 'Email me a code'}
      disabled={!step.valid || busy === 'google'}
      loading={busy === 'email'}
      onPress={step.sendCode}
    />
  );
}
