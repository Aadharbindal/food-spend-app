import { router } from 'expo-router';

import { ActionRow } from '@/ui/ActionRow';

/** The way to the week, also for somebody who wants no notifications. */
export function WeekRow() {
  return (
    <ActionRow
      label="Your week"
      notes={['Day by day, and how it went']}
      onPress={() => router.navigate('/week')}
    />
  );
}
