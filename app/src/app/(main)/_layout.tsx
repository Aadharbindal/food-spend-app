import { Stack } from 'expo-router';

import { useUploads } from '@/features/upload/useUploads';
import { SCREEN_OPTIONS } from '@/ui/screenOptions';

export default function MainLayout() {
  useUploads();
  return <Stack screenOptions={SCREEN_OPTIONS} />;
}
