import { FileText } from 'lucide-react-native';

import type { ShareNews } from '@/lib/shareIntake';
import { Banner } from '@/ui/primitives/Banner';

import { skippedText, UNUSABLE_TEXT } from './uploadText';

/** Tells of what was shared but not added, and what to do about it. */
export function ShareNotice({ news }: { news: ShareNews | null }) {
  if (news === null) return null;
  return (
    <>
      {news.skipped > 0 && <Banner icon={FileText} message={skippedText(news.skipped)} />}
      {news.unusable > 0 && <Banner icon={FileText} message={UNUSABLE_TEXT} />}
    </>
  );
}
