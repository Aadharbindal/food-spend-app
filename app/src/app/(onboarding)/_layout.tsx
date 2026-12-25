import { Stack } from 'expo-router';

import { SCREEN_OPTIONS } from '@/ui/screenOptions';

export const unstable_settings = { anchor: 'welcome' };

export default function OnboardingLayout() {
  return <Stack screenOptions={SCREEN_OPTIONS} />;
}
