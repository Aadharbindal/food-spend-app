import { ProblemText } from '@/ui/primitives/ProblemText';

import { GoogleButton } from './GoogleButton';
import { EMAIL_PROBLEM } from './problemCopy';
import type { EmailStepState } from './useEmailStep';

/** The button, and above it why the last try failed. */
export function ContinueWithGoogle({ step }: { step: EmailStepState }) {
  const failed = step.failure?.from === 'google' ? step.failure.problem : null;
  return (
    <>
      {failed !== null && (
        <ProblemText>
          {failed === 'full'
            ? EMAIL_PROBLEM.full
            : 'Couldn’t sign in with Google. Try again, or use your email instead.'}
        </ProblemText>
      )}
      <GoogleButton
        label={failed === null ? 'Continue with Google' : 'Try Google again'}
        disabled={step.busy !== null}
        onPress={step.google}
      />
    </>
  );
}
