/** Where a share leads on the app's real routes, whatever is open: one upload screen, then Home. */
import '@/features/auth/testing/appMocks';

import { act, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp, settle } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';
import { NOTICE } from '@/lib/notice';
import { NO_NEWS, withNews, type ShareNews } from '@/lib/shareNews';
import { news } from '@/lib/testing/news';
import type { QueueState } from '@/lib/uploadQueue';

import type { BatchResult } from './batchResult';
import { doneItem, queueItem } from './testing/queueItem';

const mockShare = { news: null as ShareNews | null, listeners: new Set<() => void>() };
jest.mock('@/lib/shareIntake', () => {
  const { isNoNews: nothing, withoutNews: without } =
    jest.requireActual<typeof import('@/lib/shareNews')>('@/lib/shareNews');
  return {
    ...jest.requireActual<object>('@/lib/shareIntake'),
    takeShare: () => Promise.resolve(),
    readShareNews: () => mockShare.news,
    subscribeShareNews: (listener: () => void) => {
      mockShare.listeners.add(listener);
      return () => mockShare.listeners.delete(listener);
    },
    forgetShareNews: (told: ShareNews | null) => {
      if (mockShare.news === null || told === null) return;
      const left = without(mockShare.news, told);
      mockShare.news = nothing(left) ? null : left;
      mockShare.listeners.forEach((listener) => listener());
    },
  };
});
const mockQueue = {} as QueueState;
jest.mock('@/lib/uploadQueue', () => ({
  ...jest.requireActual<object>('@/lib/uploadQueue'),
  start: () => undefined,
  useUploadQueue: () => mockQueue,
}));
const mockBatch = { data: undefined as BatchResult | undefined, error: null as Error | null };
jest.mock('./batchResult', () => ({ useBatchResult: () => mockBatch }));
jest.mock('@/ui/visuals/SuccessTile', () => ({ SuccessTile: () => null }));

const failed = queueItem({ state: 'failed', error: new ApiError('not_a_pdf', 422) });

/** Files, or something without any, shared to the running app. */
async function share(more: Partial<ShareNews>) {
  await act(async () => {
    mockShare.news = withNews(mockShare.news ?? NO_NEWS, news(more));
    mockShare.listeners.forEach((listener) => listener());
  });
  await settle();
}
const open = async (path: '/guide' | '/upload-done') => {
  await act(async () => router.navigate(path));
  await settle();
};

beforeEach(async () => {
  fake.reset();
  appGate.reset();
  fake.restoreSession('user-a');
  fake.acceptedVersion(NOTICE.version);
  mockShare.news = null;
  const nothingNew = { orders: 0, spent: 0, fees: 0, dishes: 0, photos: [] };
  Object.assign(mockBatch, { data: nothingNew, error: null });
  Object.assign(mockQueue, {
    items: [failed],
    adding: false,
    pausedUntil: null,
    stoppedBy: null,
    answers: 0,
    lastBatch: { done: [doneItem(1)], failed: [] },
  });
  await renderApp();
});

it('a share opens the upload screen over Home', async () => {
  await share({ added: 1 });
  expect(screen).toHavePathname('/upload');
  await press('Close');
  expect(screen).toHavePathname('/');
});

it('more shares go to the one that is open', async () => {
  await share({ added: 1 });
  await share({ added: 1 });
  await share({ added: 1 });
  await press('Close');
  expect(screen).toHavePathname('/');
});

it('the summary of the last upload makes way for it, and the news is still told', async () => {
  await open('/upload-done');
  await share({ unusable: 1 });
  expect(screen).toHavePathname('/upload');
  expect(screen.getByText(/There was no invoice PDF in what you shared/)).toBeTruthy();
  await press('Close');
  expect(screen).toHavePathname('/');
  expect(mockShare.news).toBeNull();
});

it('what the summary has told is not told again on the upload screen', async () => {
  await share({ unreadable: 1 });
  await open('/upload-done');
  expect(screen.getByText(/^A shared PDF couldn’t be opened/)).toBeTruthy();
  await share({ unusable: 1 });
  expect(screen).toHavePathname('/upload');
  expect(screen.getByText(/There was no invoice PDF in what you shared/)).toBeTruthy();
  expect(screen.queryByText(/couldn’t be opened/)).toBeNull();
});

it.each([null, new Error('offline')])(
  'a summary without its numbers (%s) keeps what it has not told',
  async (error) => {
    Object.assign(mockBatch, { data: undefined, error });
    await share({ unreadable: 1 });
    await open('/upload-done');
    expect(screen.queryByText(/couldn’t be opened/)).toBeNull();
    await press('See my spending');
    expect(screen).toHavePathname('/');
    expect(mockShare.news).toEqual(news({ unreadable: 1 }));
  },
);

it('a file shared before is told of on Home, and explained on the upload screen, once', async () => {
  Object.assign(mockQueue, { items: [] });
  await share({ known: 1 });
  expect(screen).toHavePathname('/');
  await press('A PDF was shared before, so it wasn’t added again. See');
  expect(screen).toHavePathname('/upload');
  expect(screen.getByText(/^This PDF was shared before/)).toBeTruthy();
  await press('Close');
  expect(screen).toHavePathname('/');
  expect(screen.queryByText(/shared before/)).toBeNull();
});

it('from the guide it goes back to the one under it', async () => {
  await share({ added: 1 });
  await open('/guide');
  await press('Choose invoices');
  expect(screen).toHavePathname('/upload');
  await press('Close');
  expect(screen).toHavePathname('/');
});
