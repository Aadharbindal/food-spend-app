import { useEffect, useSyncExternalStore } from 'react';

import {
  clearShareNews,
  readShareNews,
  subscribeShareNews,
  type ShareNews,
} from '@/lib/shareIntake';

/** What the last share brought. It is forgotten when the screen closes, unless `passedOn` (stable). */
export function useShareNews(passedOn?: () => boolean): ShareNews | null {
  const news = useSyncExternalStore(subscribeShareNews, readShareNews);
  useEffect(
    () => () => {
      if (passedOn?.() !== true) clearShareNews();
    },
    [passedOn],
  );
  return news;
}
