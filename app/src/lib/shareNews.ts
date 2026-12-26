/** What shares brought, as counts: what `shareIntake` keeps and the screens tell. */
export type ShareNews = {
  /** Files that went into the queue; one that cannot be used is on its list as failed. */
  added: number;
  /**
   * Files that were shared before, so they were not taken again. Often nobody shared anything:
   * Android hands over an old share by itself.
   */
  known: number;
  /**
   * Files that could not be opened. Nothing tells whose they were, so the next user may be told of
   * them too: accepted, as the words are neutral.
   */
  unreadable: number;
  /** Shares without any file in them, or that could not be read. */
  unusable: number;
};

export const NO_NEWS: ShareNews = { added: 0, known: 0, unreadable: 0, unusable: 0 };

/** `news` with `more` on top (`sign` -1: without it); no count goes under zero. */
function combine(news: ShareNews, more: ShareNews, sign: 1 | -1): ShareNews {
  const sum = (count: keyof ShareNews) => Math.max(0, news[count] + sign * more[count]);
  return {
    added: sum('added'),
    known: sum('known'),
    unreadable: sum('unreadable'),
    unusable: sum('unusable'),
  };
}
export const withNews = (news: ShareNews, more: ShareNews): ShareNews => combine(news, more, 1);
export const withoutNews = (news: ShareNews, told: ShareNews): ShareNews => combine(news, told, -1);

export const isNoNews = (news: ShareNews): boolean =>
  Object.values(news).every((count) => count === 0);

/** How much of it only the upload screen can show: files on its list, shares without any. */
export const forUpload = (news: ShareNews | null): number =>
  news === null ? 0 : news.added + news.unusable;

/** Whether there is more to tell than what the list of files shows by itself. */
export const needsNotice = (news: ShareNews | null): boolean =>
  news !== null && news.known + news.unreadable + news.unusable > 0;
