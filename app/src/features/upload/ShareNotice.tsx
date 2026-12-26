import { FileText } from 'lucide-react-native';

import type { ShareNews } from '@/lib/shareNews';
import { Banner } from '@/ui/primitives/Banner';

import { knownText, unreadableText, UNUSABLE_TEXT } from './uploadText';

/** Tells of what was shared but not added, and what to do about it. */
export function ShareNotice({ news }: { news: ShareNews | null }) {
  if (news === null) return null;
  return (
    <>
      {news.known > 0 && <Banner icon={FileText} message={knownText(news.known)} />}
      {news.unreadable > 0 && <Banner icon={FileText} message={unreadableText(news.unreadable)} />}
      {news.unusable > 0 && <Banner icon={FileText} message={UNUSABLE_TEXT} />}
    </>
  );
}
