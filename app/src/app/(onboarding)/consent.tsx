import { router } from 'expo-router';

import { useAuthGate } from '@/features/auth/AuthGate';
import { ConsentForm } from '@/features/consent/ConsentForm';

/** "Your data" before sign-in: the choice is kept on the phone and sent once signed in. */
export default function ConsentScreen() {
  const { agree } = useAuthGate();
  return (
    <ConsentForm
      title="Your data, your call"
      onAgree={async () => {
        await agree();
        router.navigate('/sign-in');
      }}
    />
  );
}
