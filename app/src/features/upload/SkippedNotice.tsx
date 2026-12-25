import { FileText } from 'lucide-react-native';

import type { ShareNews } from '@/lib/shareIntake';
import { Banner } from '@/ui/primitives/Banner';

import { skippedText } from './uploadText';

/** Tells of shared files that were left out, and how to add them all the same. */
export function SkippedNotice({ news }: { news: ShareNews | null }) {
  if (news === null || news.skipped === 0) return null;
  return <Banner icon={FileText} message={skippedText(news.skipped)} />;
}
