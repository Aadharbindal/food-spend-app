import { Stack } from 'expo-router';

import { usePhoneSettings } from '@/features/account/usePhoneSettings';
import { useReminder } from '@/features/account/useReminder';
import { LockedApp } from '@/features/lock/LockedApp';
import { useUploads } from '@/features/upload/useUploads';
import { rewrittenScreens } from '@/ui/rewritten';
import { SCREEN_OPTIONS } from '@/ui/screenOptions';

export default function MainLayout() {
  useUploads();
  const { settings, unreadable } = usePhoneSettings();
  useReminder(settings?.reminder);
  return (
    <LockedApp enabled={unreadable || settings?.locked}>
      <Stack screenOptions={SCREEN_OPTIONS} screenLayout={screenLayout} />
    </LockedApp>
  );
}

// The tabs see to theirs, and must keep which one is open.
const screenLayout = rewrittenScreens('(tabs)');
