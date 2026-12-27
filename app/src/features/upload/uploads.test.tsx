/** What keeps the queue going around the screens: its owner, the share, Home's numbers. */
import { QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react-native';
import type { ReactNode } from 'react';

import type { SessionState } from '@/features/auth/useSession';
import { ORDERS_QUERY_KEY } from '@/features/orders/queries';
import { deletionSent } from '@/features/settings/deletionSent';
import { createQueryClient } from '@/lib/queryClient';
import { mockAppState } from '@/lib/testing/appState';
import type { ShareNews } from '@/lib/shareNews';
import { news } from '@/lib/testing/news';
import type { QueueState } from '@/lib/uploadQueue';

import { doneItem, queueItem } from './testing/queueItem';
import { useQueueOwner } from './useQueueOwner';
import { useShareIntake } from './useShareIntake';
import { useUploads } from './useUploads';

const mockRouter = { navigate: jest.fn() };
jest.mock('expo-router', () => ({
  router: { navigate: (href: string) => mockRouter.navigate(href) as unknown },
  useNavigationContainerRef: () => ({ isReady: () => false }),
}));
const mockGate = { phase: 'ready' };
jest.mock('@/features/auth/AuthGate', () => ({ useAuthGate: () => mockGate }));
jest.mock('@/lib/supabase', () => ({ supabase: {} }));
const mockWake = jest.fn();
jest.mock('@/lib/serverWake', () => ({ wakeServer: () => mockWake() as unknown }));

const mockStore = {
  state: {} as QueueState,
  news: null as ShareNews | null,
  listeners: new Set<() => void>(),
};
const mockQueue = {
  claimQueue: jest.fn(),
  releaseQueue: jest.fn(),
  suspendQueue: jest.fn(),
  start: jest.fn(),
  sweepQueue: jest.fn(),
};
jest.mock('@/lib/uploadQueue', () => {
  const isFinished = ({ items }: QueueState) =>
    items.every(({ state }) => state === 'done' || state === 'failed');
  return {
    claimQueue: (id: string) => mockQueue.claimQueue(id) as unknown,
    releaseQueue: () => mockQueue.releaseQueue() as unknown,
    suspendQueue: () => mockQueue.suspendQueue() as unknown,
    start: () => mockQueue.start() as unknown,
    sweepQueue: () => mockQueue.sweepQueue() as unknown,
    isResting: (queue: QueueState) => isFinished(queue) || queue.pausedUntil !== null,
    readQueue: () => mockStore.state,
    subscribeQueue: (listener: () => void) => {
      mockStore.listeners.add(listener);
      return () => mockStore.listeners.delete(listener);
    },
  };
});
const mockTakeShare = jest.fn(() => Promise.resolve());
const mockForgetUnsaved = jest.fn();
const mockClaimShares = jest.fn();
jest.mock('@/lib/shareIntake', () => ({
  takeShare: () => mockTakeShare(),
  forgetUnsaved: () => mockForgetUnsaved() as unknown,
  claimShares: (id: string) => mockClaimShares(id) as unknown,
  readShareNews: () => mockStore.news,
  subscribeShareNews: () => () => undefined,
}));

const queue = (more: Partial<QueueState> = {}): QueueState => ({
  items: [],
  adding: false,
  pausedUntil: null,
  stoppedBy: null,
  answers: 0,
  lastBatch: null,
  ...more,
});

beforeEach(() => {
  jest.clearAllMocks();
  mockGate.phase = 'ready';
  Object.assign(mockStore, { state: queue(), news: null });
});
afterEach(() => jest.restoreAllMocks());

describe('useQueueOwner', () => {
  const signedIn = { status: 'signedIn', userId: 'user-a', restored: false } as SessionState;
  const signedOut = (ended: boolean): SessionState => ({
    status: 'signedOut',
    ended,
    deleted: false,
  });
  const follow = async (...sessions: SessionState[]) => {
    const [first, ...rest] = sessions;
    const { rerender } = await renderHook((session: SessionState) => useQueueOwner(session), {
      initialProps: first as SessionState,
    });
    for (const session of rest) await rerender(session);
    return rerender;
  };

  it('gives the queue to the signed-in user and deletes it on sign-out', async () => {
    await follow({ status: 'loading' }, signedIn, signedOut(false));
    expect(mockQueue.claimQueue).toHaveBeenCalledWith('user-a');
    expect(mockClaimShares).toHaveBeenCalledWith('user-a');
    expect(mockQueue.releaseQueue).toHaveBeenCalledTimes(1);
    expect(mockForgetUnsaved).toHaveBeenCalledTimes(1);
    expect(mockQueue.suspendQueue).not.toHaveBeenCalled();
  });

  it('keeps it when the session ended by itself', async () => {
    await follow(signedIn, signedOut(true));
    expect(mockQueue.suspendQueue).toHaveBeenCalledTimes(1);
    expect(mockForgetUnsaved).not.toHaveBeenCalled();
    expect(mockQueue.releaseQueue).not.toHaveBeenCalled();
  });

  it('deletes it when the session ended while the account was being deleted', async () => {
    const rerender = await follow(signedIn);
    deletionSent('user-a');
    await rerender(signedOut(true));
    expect(mockQueue.releaseQueue).toHaveBeenCalledTimes(1);
    expect(mockForgetUnsaved).toHaveBeenCalledTimes(1);
    expect(mockQueue.suspendQueue).not.toHaveBeenCalled();
  });

  it('keeps it again once a new sign-in has shown that the account is there', async () => {
    deletionSent('user-a');
    await follow(signedOut(true), signedIn, signedOut(true));
    expect(mockQueue.suspendQueue).toHaveBeenCalledTimes(1);
    expect(mockQueue.releaseQueue).not.toHaveBeenCalled();
  });

  it('leaves files from before a sign-in alone', async () => {
    await follow({ status: 'loading' }, signedOut(false));
    expect(mockQueue.releaseQueue).not.toHaveBeenCalled();
  });
});

describe('useUploads', () => {
  const client = createQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const show = (state: QueueState) =>
    act(() => {
      mockStore.state = state;
      mockStore.listeners.forEach((listener) => listener());
    });

  it('wakes the server when the app opens and on every return, once the user is in', async () => {
    const app = mockAppState();
    mockGate.phase = 'signedOut';
    const { rerender } = await renderHook(() => useUploads(), { wrapper });
    expect(mockWake).not.toHaveBeenCalled();
    mockGate.phase = 'ready';
    await rerender(undefined);
    expect(mockWake).toHaveBeenCalledTimes(1);
    await act(() => app.change('active'));
    expect(mockWake).toHaveBeenCalledTimes(2);
  });

  it('starts once the app is open, and again on every return', async () => {
    const app = mockAppState();
    mockGate.phase = 'consent';
    const { rerender } = await renderHook(() => useUploads(), { wrapper });
    expect(mockQueue.start).not.toHaveBeenCalled();
    mockGate.phase = 'ready';
    await rerender(undefined);
    expect(mockQueue.start).toHaveBeenCalledTimes(1);
    await act(() => app.change('active'));
    expect(mockQueue.start).toHaveBeenCalledTimes(2);
  });

  it('opens the upload screen on a share, but not over the consent', async () => {
    mockStore.news = news({ added: 1, known: 1 });
    mockGate.phase = 'consent';
    const { rerender } = await renderHook(() => useUploads(), { wrapper });
    expect(mockRouter.navigate).not.toHaveBeenCalled();
    mockGate.phase = 'ready';
    await rerender(undefined);
    expect(mockRouter.navigate).toHaveBeenCalledWith('/upload');
  });

  it.each([
    ['says so when nothing was in it', news({ unusable: 1 }), 1],
    ['stays where the user is for an old share', news({ known: 2 }), 0],
    ['opens it for an old share and one with nothing in it', news({ known: 1, unusable: 1 }), 1],
  ])('%s', async (_, news, times) => {
    mockStore.news = news;
    await renderHook(() => useUploads(), { wrapper });
    expect(mockRouter.navigate).toHaveBeenCalledTimes(times);
  });

  it('does not open it again for an old share on top of the news it was opened for', async () => {
    mockStore.news = news({ added: 1 });
    const { rerender } = await renderHook(() => useUploads(), { wrapper });
    mockStore.news = news({ added: 1, known: 1 });
    await rerender(undefined);
    expect(mockRouter.navigate).toHaveBeenCalledTimes(1);
    mockStore.news = news({ added: 2, known: 1 });
    await rerender(undefined);
    expect(mockRouter.navigate).toHaveBeenCalledTimes(2);
  });

  it('does not render the layout for each step of a file', async () => {
    let renders = 0;
    await renderHook(
      () => {
        renders += 1;
        useUploads();
      },
      { wrapper },
    );
    await show(queue({ items: [queueItem()] }));
    const before = renders;
    await show(queue({ items: [queueItem({ state: 'uploading' })] }));
    await show(queue({ items: [queueItem(), queueItem()] }));
    expect(renders).toBe(before);
  });

  it('reads the orders again in batches, not after every file', async () => {
    const spy = jest.spyOn(client, 'invalidateQueries').mockResolvedValue(undefined);
    const waiting = [queueItem()];
    await renderHook(() => useUploads(), { wrapper });
    for (let answers = 1; answers <= 25; answers += 1) {
      await show(queue({ items: waiting, answers }));
    }
    expect(spy).toHaveBeenCalledTimes(2);
    await show(queue({ items: [doneItem(1)], answers: 26 }));
    expect(spy).toHaveBeenCalledTimes(3);
    expect(spy).toHaveBeenLastCalledWith({ queryKey: ORDERS_QUERY_KEY });
    // Nothing new since.
    await show(queue({ items: [], answers: 26 }));
    expect(spy).toHaveBeenCalledTimes(3);
  });
});

it('useShareIntake sweeps and looks for a share at the start and on every return', async () => {
  const app = mockAppState();
  const { unmount } = await renderHook(() => useShareIntake());
  await act(() => app.change('active'));
  expect(mockTakeShare).toHaveBeenCalledTimes(2);
  expect(mockQueue.sweepQueue).toHaveBeenCalledTimes(2);
  await unmount();
  expect(app.listeners.size).toBe(0);
});
