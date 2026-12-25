import { router } from 'expo-router';

import { TextLink } from '@/ui/primitives/TextLink';

/** To the guide, from wherever there is no invoice yet. */
export function GuideLink() {
  return (
    <TextLink
      role="link"
      label="How to get your invoices"
      onPress={() => router.navigate('/guide')}
    />
  );
}
