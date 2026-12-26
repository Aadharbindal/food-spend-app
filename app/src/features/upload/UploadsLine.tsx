import { useSyncExternalStore } from 'react';

import { readShareNews, subscribeShareNews } from '@/lib/shareIntake';
import { useUploadQueue } from '@/lib/uploadQueue';
import { Banner } from '@/ui/primitives/Banner';

import { uploadsText } from './uploadText';

/**
 * For Home: how the files on the upload list are getting on, and the way to them. It also tells of
 * shared files that were left out, as those do not open the upload screen by themselves. The news
 * stays unread here: the upload screen explains it, and forgets it when it closes.
 */
export function UploadsLine({ onPress }: { onPress: () => void }) {
  const news = useSyncExternalStore(subscribeShareNews, readShareNews);
  const text = uploadsText(useUploadQueue(), news?.skipped ?? 0);
  return text === null ? null : <Banner message={text} action={{ label: 'See', onPress }} />;
}
