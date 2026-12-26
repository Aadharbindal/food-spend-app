/** Where a share leads on the app's real routes, whatever is open: one upload screen, then Home. */
import '@/features/auth/testing/appMocks';

import { act, screen } from '@testing-library/react-native';
import { router } from 'expo-router';

import { fake } from '@/features/auth/testing/fakeSupabase';
import { press, renderApp, settle } from '@/features/auth/testing/renderApp';
import { appGate } from '@/lib/appGate';
import { ApiError } from '@/lib/errors';
import { NOTICE } from '@/lib/notice';
import type { ShareNews } from '@/lib/shareIntake';
import type { QueueState } from '@/lib/uploadQueue';

import { doneItem, queueItem } from './testing/queueItem';

const mockShare = { news: null as ShareNews | null, listeners: new Set<() => void>() };
jest.mock('@/lib/shareIntake', () => {
  const set = (news: ShareNews | null) => {
    mockShare.news = news;
    mockShare.listeners.forEach((listener) => listener());
  };
  return {
    ...jest.requireActual<object>('@/lib/shareIntake'),
    takeShare: () => Promise.resolve(),
    readShareNews: () => mockShare.news,
    subscribeShareNews: (listener: () => void) => {
      mockShare.listeners.add(listener);
      return () => mockShare.listeners.delete(listener);
    },
    clearShareNews: () => set(null),
  };
});
const mockQueue = {} as QueueState;
jest.mock('@/lib/uploadQueue', () => ({
  ...jest.requireActual<object>('@/lib/uploadQueue'),
  start: () => undefined,
  useUploadQueue: () => mockQueue,
}));
jest.mock('@/ui/visuals/SuccessTile', () => ({ SuccessTile: () => null }));

const failed = queueItem({ state: 'failed', error: new ApiError('not_a_pdf', 422) });

/** Files, or something without any, shared to the running app. */
async function share(more: Partial<ShareNews>) {
  const before = mockShare.news ?? { added: 0, skipped: 0, unusable: 0 };
  await act(async () => {
    mockShare.news = {
      added: before.added + (more.added ?? 0),
      skipped: before.skipped + (more.skipped ?? 0),
      unusable: before.unusable + (more.unusable ?? 0),
    };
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

it('a file shared before is told of on Home, and explained on the upload screen, once', async () => {
  Object.assign(mockQueue, { items: [] });
  await share({ skipped: 1 });
  expect(screen).toHavePathname('/');
  await press('A file you shared was left out. See');
  expect(screen).toHavePathname('/upload');
  expect(screen.getByText(/already shared before/)).toBeTruthy();
  await press('Close');
  expect(screen).toHavePathname('/');
  expect(screen.queryByText(/left out/)).toBeNull();
});

it('from the guide it goes back to the one under it', async () => {
  await share({ added: 1 });
  await open('/guide');
  await press('Choose invoices');
  expect(screen).toHavePathname('/upload');
  await press('Close');
  expect(screen).toHavePathname('/');
});
