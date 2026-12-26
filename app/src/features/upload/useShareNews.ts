import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';

import {
  clearShareNews,
  readShareNews,
  subscribeShareNews,
  type ShareNews,
} from '@/lib/shareIntake';

/** How much of the news only the upload screen can show: files on its list, shares without any. */
export const forUpload = (news: ShareNews | null): number =>
  news === null ? 0 : news.added + news.unusable;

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

/** For the summary: a share that comes in while it is open is left for the upload screen. */
export function useSummedUpNews(): ShareNews | null {
  const [before] = useState(() => forUpload(readShareNews()));
  return useShareNews(useCallback(() => forUpload(readShareNews()) > before, [before]));
}
