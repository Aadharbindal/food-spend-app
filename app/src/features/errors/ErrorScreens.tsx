/**
 * What shows in place of a screen that failed to render. The routes export these as their
 * `ErrorBoundary`. Nothing is tried again until the user asks, so an error that comes back only
 * shows the same screen again. What the error says is neither shown nor passed on: it may quote
 * personal data.
 */
import { useQueryClient } from '@tanstack/react-query';
import { router, SplashScreen, type ErrorBoundaryProps } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { CircleAlert } from 'lucide-react-native';
import { useEffect, type ReactNode } from 'react';

import { Button } from '@/ui/primitives/Button';
import { Icon } from '@/ui/primitives/Icon';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';

type Failed = Pick<ErrorBoundaryProps, 'retry'>;

/** For the root layout: it stands in for the whole app, so it uses none of the app's providers. */
export function AppError({ retry }: Failed) {
  // The app may have failed before it got to hide the splash.
  useEffect(() => SplashScreen.hide(), []);
  return (
    <>
      <StatusBar style="light" />
      <SomethingWrong onRetry={() => void retry()} />
    </>
  );
}

/** For the signed-in screens: Settings stays in reach, and with it export and account delete. */
export function ScreenError({ retry }: Failed) {
  const readAgain = useReadAgain(retry);
  return (
    <SomethingWrong
      onRetry={readAgain}
      other={
        <TextLink role="link" label="Open Settings" onPress={() => router.navigate('/settings')} />
      }
    />
  );
}

/** For Settings itself. */
export function SettingsError({ retry }: Failed) {
  return <SomethingWrong onRetry={useReadAgain(retry)} />;
}

/**
 * What the failed screen had read may be what it failed on, and a cached value would fail it again.
 * It is no longer on screen, so its reads count as inactive; those of the screens below stay.
 */
function useReadAgain(retry: Failed['retry']): () => void {
  const queryClient = useQueryClient();
  return () => {
    queryClient.removeQueries({ type: 'inactive' });
    void retry();
  };
}

function SomethingWrong({ onRetry, other }: { onRetry: () => void; other?: ReactNode }) {
  return (
    <StateScreen
      art={<Icon icon={CircleAlert} size="hero" color="muted" />}
      title="Something went wrong"
      body="This screen couldn’t be shown. Your data is safe."
      footer={
        <>
          <Button kind="primary" label="Try again" onPress={onRetry} />
          {other}
        </>
      }
    />
  );
}
