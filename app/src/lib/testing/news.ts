import { NO_NEWS, type ShareNews } from '../shareNews';

/** What a share brought; counts not named are zero. */
export const news = (more: Partial<ShareNews>): ShareNews => ({ ...NO_NEWS, ...more });
