import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';

import { forgetShareNews, readShareNews, subscribeShareNews } from '@/lib/shareIntake';
import { forUpload, NO_NEWS, type ShareNews } from '@/lib/shareNews';

/** Kept until the screen that tells of it closes. */
export const useUntoldNews = (): ShareNews | null =>
  useSyncExternalStore(subscribeShareNews, readShareNews);

/** What the screen has told is forgotten when it closes, unless `passedOn` (stable). */
function useForgetOnClose(told: ShareNews | null, passedOn?: () => boolean): void {
  const latest = useRef(told);
  useEffect(() => {
    latest.current = told;
  }, [told]);
  useEffect(
    () => () => {
      if (passedOn?.() !== true) forgetShareNews(latest.current);
    },
    [passedOn],
  );
}

/** For the upload screen: what the last shares brought. */
export function useShareNews(passedOn: () => boolean): ShareNews | null {
  const news = useUntoldNews();
  useForgetOnClose(news, passedOn);
  return news;
}

/**
 * For the summary: a share that comes in while it is open is left for the upload screen, and so is
 * everything while the summary is not `shown` yet, except the added files: those are in the batch
 * it sums up, and kept, they would open an empty upload screen later.
 */
export function useSummedUpNews(shown: boolean): ShareNews | null {
  const news = useUntoldNews();
  const [told, setTold] = useState(news);
  if (news !== told && forUpload(news) <= forUpload(told)) setTold(news);
  const forgotten = useMemo(
    () => (shown || told === null ? told : { ...NO_NEWS, added: told.added }),
    [shown, told],
  );
  useForgetOnClose(forgotten);
  return told;
}
