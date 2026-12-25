import { Stack } from 'expo-router';

import { SCREEN_OPTIONS } from '@/ui/screenOptions';

export default function MainLayout() {
  return <Stack screenOptions={SCREEN_OPTIONS} />;
}
