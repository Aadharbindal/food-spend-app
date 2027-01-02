/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, screen } from '@testing-library/react-native';
import * as DocumentPicker from 'expo-document-picker';
import * as Haptics from 'expo-haptics';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';
import { listRow } from '@/features/orders/testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  reads,
  renderScreen,
  resetScreen,
  settle,
} from '@/features/orders/testing/renderScreen';
import { ApiError } from '@/lib/errors';
import { saveBudget } from '@/lib/budget';
import type { ShareNews } from '@/lib/shareNews';
import { news } from '@/lib/testing/news';
import type { Batch, QueueState } from '@/lib/uploadQueue';

import { tokens } from '@/ui/tokens';

import type { BatchResult } from './batchResult';
import { doneItem, queueItem } from './testing/queueItem';
import { UploadDoneScreen } from './UploadDoneScreen';
import { UploadScreen } from './UploadScreen';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('@/ui/testing/skiaMock').skiaMock(),
);
jest.mock('react-native-reanimated', () => ({
  ...jest.requireActual<object>('react-native-reanimated'),
  __esModule: true, // or its default export is lost
  measure: () => null, // no native views to measure here
}));
jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
const mockPaper = jest.fn((_: object) => null);
jest.mock('@/ui/visuals/InvoicePaper', () => ({
  InvoicePaper: (props: object) => mockPaper(props),
}));
const mockTile = jest.fn((_: { height: number }) => null);
jest.mock('@/ui/visuals/SuccessTile', () => ({
  SuccessTile: (props: { height: number }) => mockTile(props),
}));
jest.mock('@/lib/supabase', () => ({
  supabase: {},
  storedAccount: () => Promise.resolve({ id: 'user-a', email: null }),
}));
jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);
const mockServer = { starting: false, wake: jest.fn() };
jest.mock('@/lib/serverWake', () => ({
  wakeServer: () => mockServer.wake() as unknown,
  useServerStarting: () => mockServer.starting,
}));
jest.mock('@/features/orders/queries', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .queriesModule(),
);
const mockRedirect = jest.fn((_: object) => null);
const mockDismissTo = jest.fn();
jest.mock('expo-router', () => {
  const module = jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .routerModule();
  const router = { ...module.router, dismissTo: (href: string) => mockDismissTo(href) as unknown };
  return { ...module, router, Redirect: (props: object) => mockRedirect(props) };
});
jest.mock('expo-document-picker', () => ({ getDocumentAsync: jest.fn() }));
jest.mock('expo-haptics', () => ({
  impactAsync: jest.fn(() => Promise.resolve()),
  ImpactFeedbackStyle: { Light: 'light' },
}));

const mockStore = {
  state: {} as QueueState,
  news: null as ShareNews | null,
  listeners: new Set<() => void>(),
};
const mockQueue = {
  enqueue: jest.fn((_: unknown) => Promise.resolve()),
  cancel: jest.fn(),
  retry: jest.fn(),
  retryAll: jest.fn(),
  finishBatch: jest.fn(),
};
jest.mock('@/lib/uploadQueue', () => {
  const { useSyncExternalStore } = jest.requireActual<typeof import('react')>('react');
  return {
    enqueue: (files: unknown) => mockQueue.enqueue(files),
    cancel: (id: string) => mockQueue.cancel(id) as unknown,
    retry: (id: string) => mockQueue.retry(id) as unknown,
    retryAll: () => mockQueue.retryAll() as unknown,
    finishBatch: () => mockQueue.finishBatch() as unknown,
    isFinished: ({ items, adding }: QueueState) =>
      !adding && items.every(({ state }) => state === 'done' || state === 'failed'),
    useUploadQueue: () =>
      useSyncExternalStore(
        (listener) => {
          mockStore.listeners.add(listener);
          return () => mockStore.listeners.delete(listener);
        },
        () => mockStore.state,
      ),
  };
});
jest.mock('@/lib/shareIntake', () => ({
  readShareNews: () => mockStore.news,
  subscribeShareNews: () => () => undefined,
  forgetShareNews: (told: ShareNews | null) => mockForget(told),
}));
const mockForget = jest.fn<void, [ShareNews | null]>();
const mockResult = jest.fn<Promise<BatchResult>, []>();
jest.mock('./batchResult', () => {
  const { useQuery } =
    jest.requireActual<typeof import('@tanstack/react-query')>('@tanstack/react-query');
  return { useBatchResult: () => useQuery({ queryKey: ['batch'], queryFn: () => mockResult() }) };
});

const picker = jest.mocked(DocumentPicker.getDocumentAsync);
const queue = (more: Partial<QueueState> = {}): QueueState => ({
  items: [],
  adding: false,
  pausedUntil: null,
  stoppedBy: null,
  answers: 0,
  lastBatch: null,
  ...more,
});
const show = async (more: Partial<QueueState>) => {
  mockStore.state = queue(more);
  await renderScreen(<UploadScreen />);
};
const failedItem = (code: 'network' | 'password_protected_pdf' | 'internal_error') =>
  queueItem({ state: 'failed', error: new ApiError(code, 500, { requestId: 'req-9' }) });

beforeEach(() => {
  secureItems.clear();
  resetScreen();
  jest.clearAllMocks();
  navigation.router.canGoBack.mockReturnValue(true);
  reads.orders.mockResolvedValue([listRow({ id: 'order-1' })]);
  Object.assign(mockStore, { state: queue(), news: null });
  mockServer.starting = false;
});
afterEach(leaveScreen);

describe('UploadScreen', () => {
  it('wakes the server when it opens, and says so while that takes long', async () => {
    mockServer.starting = true;
    await show({});
    expect(mockServer.wake).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Starting our server. This can take a minute.')).toBeTruthy();
    await leaveScreen();
    mockServer.starting = false;
    await show({});
    expect(screen.queryByText(/Starting our server/)).toBeNull();
  });

  it('asks for PDFs when there are none, and adds what is chosen', async () => {
    picker.mockResolvedValue({
      canceled: false,
      assets: [{ uri: 'content://a', name: 'a.pdf', lastModified: 0 }],
    });
    await show({});
    expect(screen.getByRole('header', { name: 'Add your invoices' })).toBeTruthy();
    await press('Choose PDFs');
    expect(picker).toHaveBeenCalledWith(
      expect.objectContaining({ multiple: true, copyToCacheDirectory: false }),
    );
    expect(mockQueue.enqueue).toHaveBeenCalledWith([{ uri: 'content://a', name: 'a.pdf' }]);
  });

  it('leads to the guide only while there is no file', async () => {
    await show({});
    await press('How to get your invoices', 'link');
    expect(navigation.router.navigate).toHaveBeenCalledWith('/guide');
    await screen.unmount();
    await show({ items: [failedItem('network')] });
    expect(screen.queryByText('How to get your invoices')).toBeNull();
  });

  it('opens one picker for a double tap, and changes nothing when it is closed', async () => {
    let close = (_: DocumentPicker.DocumentPickerResult) => undefined as void;
    picker.mockImplementation(() => new Promise((resolve) => (close = resolve)));
    await show({});
    const button = screen.getByRole('button', { name: 'Choose PDFs' });
    await fireEvent.press(button);
    await fireEvent.press(button);
    expect(picker).toHaveBeenCalledTimes(1);
    await act(async () => close({ canceled: true, assets: null }));
    await settle();
    expect(mockQueue.enqueue).not.toHaveBeenCalled();
  });

  it('says when the files could not be opened', async () => {
    picker.mockRejectedValue(new Error('no file app'));
    await show({});
    await press('Choose PDFs');
    expect(screen.getByText('Your files couldn’t be opened. Try again.')).toBeTruthy();
  });

  it('says when a share had no invoice in it', async () => {
    mockStore.news = news({ unusable: 1 });
    await show({});
    expect(screen.getByRole('header', { name: 'No invoice in what you shared' })).toBeTruthy();
  });

  it('says it also when there are files on the list', async () => {
    mockStore.news = news({ unusable: 1 });
    await show({ items: [queueItem()] });
    expect(screen.getByRole('header', { name: 'Adding 1 invoice' })).toBeTruthy();
    expect(screen.getByText(/There was no invoice PDF in what you shared/)).toBeTruthy();
  });

  it.each([
    [{ known: 1 }, /^This PDF was shared before, so it wasn’t added again\..*“Choose PDFs”/],
    [{ known: 2 }, /^2 PDFs were shared before, so they weren’t added again\..*“Choose PDFs”/],
    [
      { unreadable: 1 },
      /^A shared PDF couldn’t be opened\. If its order is missing, use “Choose PDFs”/,
    ],
    [
      { unreadable: 2 },
      /^2 shared PDFs couldn’t be opened\. If their orders are missing, use “Choose PDFs”/,
    ],
  ])('tells of shared files it did not take, and how to add them (%j)', async (more, text) => {
    mockStore.news = news(more);
    await show({});
    expect(screen.getByRole('header', { name: 'Add your invoices' })).toBeTruthy();
    expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Choose PDFs' })).toBeTruthy();
    await screen.unmount();
    expect(mockForget).toHaveBeenCalledWith(news(more));
  });

  it('leaves that for the summary to say when it goes on to it', async () => {
    mockStore.news = news({ added: 1, known: 1 });
    await show({ items: [doneItem(1)] });
    await screen.unmount();
    expect(mockForget).not.toHaveBeenCalled();
  });

  it('has one “Try again” for everything while the server fails', async () => {
    await show({
      items: [failedItem('internal_error'), failedItem('internal_error'), queueItem()],
      stoppedBy: new ApiError('unexpected', 502),
    });
    expect(screen.getByText(/Our server isn’t answering/)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: 'Try again' })).toHaveLength(1);
    await press('Try again');
    expect(mockQueue.retryAll).toHaveBeenCalledTimes(1);
  });

  it('does not call a file “already added” when a lost answer may have added it', async () => {
    await show({
      items: [doneItem(7, { name: 'a.pdf', duplicate: true, unansweredSince: 5 }), queueItem()],
    });
    expect(screen.getByLabelText('a.pdf, Done, Order found')).toBeTruthy();
  });

  it('shows how each file stands and the progress, in files', async () => {
    const items = [
      doneItem(1, { name: 'a.pdf' }),
      doneItem(2, { name: 'b.pdf', duplicate: true }),
      queueItem({ name: 'c.pdf', state: 'uploading' }),
      queueItem({ name: 'd.pdf' }),
    ];
    await show({ items });
    expect(screen.getByRole('header', { name: 'Adding 4 invoices' })).toBeTruthy();
    expect(screen.getByText('2 of 4 done')).toBeTruthy();
    expect(screen.getByLabelText('a.pdf, Added, Dum Pukht House · ₹486')).toBeTruthy();
    expect(screen.getByLabelText('b.pdf, Already added, Order found')).toBeTruthy();
    expect(screen.getByLabelText('c.pdf, Adding')).toBeTruthy();
    expect(mockPaper).toHaveBeenLastCalledWith({ scene: 'drop', sheets: 4, progress: 2 });

    await press('Remove d.pdf');
    expect(mockQueue.cancel).toHaveBeenCalledWith(items[3]?.id);
    expect(screen.queryByRole('button', { name: 'Remove a.pdf' })).toBeNull();
    expect(navigation.router.replace).not.toHaveBeenCalled();
  });

  it('gives the picture no room once there are only files that failed', async () => {
    await show({ items: [failedItem('network'), failedItem('password_protected_pdf')] });
    expect(mockPaper).not.toHaveBeenCalled();
    await screen.unmount();
    await show({ items: [failedItem('network'), queueItem()] });
    expect(mockPaper).toHaveBeenCalled();
  });

  it('has the same margins for words, files and buttons', async () => {
    await show({ items: [queueItem({ name: 'a.pdf' })] });
    const margin = { paddingHorizontal: tokens.space.screen };
    expect(screen.getByTestId('screen-footer')).toHaveStyle(margin);
    const title = screen.getByRole('header', { name: 'Adding 1 invoice' });
    expect(title.parent?.parent).toHaveStyle(margin);
    const close = screen.getByRole('button', { name: 'Close' });
    expect(close.parent).toHaveStyle({ right: tokens.space.corner });
    expect(screen.getByLabelText('a.pdf, Waiting').parent?.parent).toHaveStyle(margin);
  });

  it('offers another try only where it can help', async () => {
    const items = [failedItem('internal_error'), failedItem('password_protected_pdf')];
    await show({ items });
    expect(screen.getByRole('header', { name: '2 files couldn’t be added' })).toBeTruthy();
    expect(screen.getByText(/request ID req-9/)).toBeTruthy();
    expect(screen.getByText(/This PDF has a password/)).toBeTruthy();
    expect(screen.getAllByRole('button', { name: 'Try again' })).toHaveLength(1);
    await press('Try again');
    expect(mockQueue.retry).toHaveBeenCalledWith(items[0]?.id);
    // Nothing was added, so there is nothing to sum up.
    expect(navigation.router.replace).not.toHaveBeenCalled();
  });

  it.each([
    [{ pausedUntil: new Date('2026-12-25T17:12:00Z') }, /Paused until 25 Dec · 10:42 PM/],
    [{ stoppedBy: new ApiError('network', 0) }, /Can’t reach Spendish/],
    [{ stoppedBy: new ApiError('unauthorized', 401) }, /You’ve been signed out/],
  ])('says why it waits (%#)', async (why, message) => {
    await show({ items: [queueItem()], ...why });
    expect(screen.getByText(message)).toBeTruthy();
  });

  it('goes on to the summary when the last file is done, but only from here', async () => {
    navigation.focused = false;
    await show({ items: [doneItem(1)] });
    expect(mockQueue.finishBatch).not.toHaveBeenCalled();
    navigation.focused = true;
    await act(() => {
      mockStore.state = { ...mockStore.state };
      mockStore.listeners.forEach((listener) => listener());
    });
    expect(mockQueue.finishBatch).toHaveBeenCalledTimes(1);
    expect(navigation.router.replace).toHaveBeenCalledWith('/upload-done');
  });

  it('can be left while files are waiting', async () => {
    await show({ items: [queueItem()] });
    expect(screen.getByText(/You can leave this screen/)).toBeTruthy();
    await press('Close');
    expect(navigation.router.back).toHaveBeenCalled();
  });
});

describe('UploadDoneScreen', () => {
  const RESULT: BatchResult = {
    orders: 12,
    added: [],
    spent: 391250,
    fees: 40200,
    dishes: 31,
    photos: ['samosa'],
  };
  const open = async (batch: Partial<Batch>) => {
    mockStore.state = queue({ lastBatch: { done: [], failed: [], ...batch } });
    await renderScreen(<UploadDoneScreen />);
  };

  it('celebrates what was added, with a light haptic', async () => {
    mockResult.mockResolvedValue(RESULT);
    await open({ done: [doneItem(1)] });
    expect(screen.getByRole('header', { name: '12 orders added' })).toBeTruthy();
    expect(screen.getByLabelText('₹3,912.50 spent')).toBeTruthy();
    expect(screen.getByLabelText('31 dishes')).toBeTruthy();
    expect(screen.getByLabelText('₹402 in fees')).toBeTruthy();
    expect(screen.getByText('Encrypted, and deleted after 30 days.')).toBeTruthy();
    expect(Haptics.impactAsync).toHaveBeenCalledTimes(1);
    expect(Haptics.impactAsync).toHaveBeenCalledWith('light');
    const count = screen.getByRole('header', { name: '12 orders added' });
    expect(count.parent).toHaveStyle({ paddingHorizontal: tokens.space.screen });
    await press('See my spending');
    expect(mockDismissTo).toHaveBeenCalledWith('/');
  });

  it.each([
    ['failed files', { failed: [failedItem('password_protected_pdf')] }, null],
    ['files shared before', {}, news({ added: 1, known: 1 })],
    ['files that cannot be opened', {}, news({ added: 1, unreadable: 1 })],
    ['a share without a file', {}, news({ added: 1, unusable: 1 })],
  ])('makes the picture smaller when it has %s to tell of too', async (_, batch, told) => {
    mockResult.mockResolvedValue(RESULT);
    mockStore.news = news({ added: 1 });
    await open({ done: [doneItem(1)] });
    const alone = mockTile.mock.lastCall?.[0].height ?? 0;
    await screen.unmount();
    mockStore.news = told;
    await open({ done: [doneItem(1)], ...batch });
    expect(mockTile.mock.lastCall?.[0].height).toBeLessThan(alone);
  });

  describe('with a budget', () => {
    const today = new Date().toISOString();
    const rows = [
      listRow({ id: 'old', ordered_at: today, grand_total: 300000 }),
      listRow({ id: 'new', ordered_at: today, grand_total: 131000 }),
      listRow({ id: 'small', ordered_at: today, grand_total: 1000 }),
    ];
    const withoutSmall = rows.slice(0, 2);
    const added = (...ids: string[]) =>
      mockResult.mockResolvedValue({
        ...RESULT,
        orders: ids.length,
        added: rows.filter(({ id }) => ids.includes(id)),
      });

    it('warns when the added orders take the month past 80% of it', async () => {
      await saveBudget('user-a', 500000);
      reads.orders.mockResolvedValue(withoutSmall);
      added('new');
      await open({ done: [doneItem(1)] });
      expect(screen.getByText(/^86% of .*’s budget is used$/)).toBeTruthy();
      expect(screen.getByText('₹4,310 of ₹5,000')).toBeTruthy();
      expect(screen.getByText('₹690 left')).toBeTruthy();
    });

    it('warns when they use it up', async () => {
      await saveBudget('user-a', 400000);
      reads.orders.mockResolvedValue(withoutSmall);
      added('new');
      await open({ done: [doneItem(1)] });
      expect(screen.getByText(/’s budget is used up$/)).toBeTruthy();
      expect(screen.getByText('₹310 over')).toBeTruthy();
    });

    it('does not warn twice: the limit was passed before', async () => {
      await saveBudget('user-a', 500000);
      reads.orders.mockResolvedValue(rows);
      added('small');
      await open({ done: [doneItem(1)] });
      expect(screen.queryByText(/budget is used/)).toBeNull();
    });

    it('knows before the list of orders is read again, and counts none twice', async () => {
      await saveBudget('user-a', 500000);
      reads.orders.mockResolvedValue(rows.slice(0, 1));
      added('new');
      await open({ done: [doneItem(1)] });
      expect(screen.getByText('₹4,310 of ₹5,000')).toBeTruthy();
    });

    it('makes the picture smaller, so the warning is seen without scrolling', async () => {
      reads.orders.mockResolvedValue(withoutSmall);
      added('new');
      await open({ done: [doneItem(1)] });
      const alone = mockTile.mock.lastCall?.[0].height ?? 0;
      await screen.unmount();
      await saveBudget('user-a', 500000);
      await open({ done: [doneItem(1)] });
      expect(mockTile.mock.lastCall?.[0].height).toBeLessThan(alone);
    });
  });

  it('counts the files that were not added, and leads to them', async () => {
    mockResult.mockResolvedValue({ ...RESULT, orders: 1, dishes: 1 });
    const failed = Array.from({ length: 5 }, () => failedItem('password_protected_pdf'));
    await open({ done: [doneItem(1)], failed });
    expect(screen.getByRole('header', { name: '1 order added' })).toBeTruthy();
    expect(screen.getByRole('header', { name: '5 files couldn’t be added' })).toBeTruthy();
    // Their names and reasons are behind the link: the reward has no room for them.
    expect(screen.queryByText(/This PDF has a password/)).toBeNull();
    await press('Go to those files');
    expect(navigation.router.replace).toHaveBeenCalledWith('/upload');
  });

  it('names them, and why, when there is nothing to celebrate', async () => {
    mockResult.mockResolvedValue({ ...RESULT, orders: 0 });
    const failed = Array.from({ length: 5 }, () => failedItem('password_protected_pdf'));
    await open({ done: [doneItem(1, { duplicate: true })], failed });
    expect(screen.getAllByText(/This PDF has a password/)).toHaveLength(3);
    expect(screen.getByText('and 2 more')).toBeTruthy();
  });

  it('says which shared files could not be opened', async () => {
    mockStore.news = news({ added: 1, unreadable: 2 });
    mockResult.mockResolvedValue(RESULT);
    await open({ done: [doneItem(1)] });
    expect(screen.getByText(/2 shared PDFs couldn’t be opened/)).toBeTruthy();
  });

  it.each([
    ['still counts', () => new Promise<BatchResult>(() => undefined)],
    ['could not count', () => Promise.reject(new ApiError('unauthorized', 401))],
  ])('forgets only the added files when it %s', async (_, result) => {
    mockStore.news = news({ added: 2, known: 1, unreadable: 1 });
    mockResult.mockImplementation(result);
    await open({ done: [doneItem(1)] });
    await screen.unmount();
    // Added files left in the news would open the upload screen again, with nothing on it.
    expect(mockForget.mock.calls).toEqual([[news({ added: 2 })]]);
  });

  it('leaves a share that comes in meanwhile for the upload screen to tell of', async () => {
    mockStore.news = news({ added: 1, known: 1 });
    mockResult.mockResolvedValue(RESULT);
    await open({ done: [doneItem(1)] });
    mockStore.news = news({ added: 1, known: 1, unusable: 1 });
    await screen.unmount();
    expect(mockForget).toHaveBeenCalledWith(news({ added: 1, known: 1 }));
  });

  it.each([
    [[doneItem(1, { duplicate: true })], 'Already up to date', /This order was already/],
    [[doneItem(1), doneItem(2)], 'Already up to date', /All 2 invoices/],
    [
      [doneItem(1, { duplicate: true }), doneItem(2, { orderId: undefined })],
      'Already up to date',
      /No order could be read from 1 other invoice, which was saved/,
    ],
    [[doneItem(1, { orderId: undefined })], 'No order found', /1 invoice was saved/],
  ])('says calmly when nothing is new (%#)', async (done, title, body) => {
    mockResult.mockResolvedValue({
      orders: 0,
      added: [],
      spent: 0,
      fees: 0,
      dishes: 0,
      photos: [],
    });
    await open({ done });
    expect(screen.getByRole('header', { name: title })).toBeTruthy();
    expect(screen.getByText(body)).toBeTruthy();
    expect(Haptics.impactAsync).not.toHaveBeenCalled();
  });

  it('celebrates nothing while it does not know, and can try again', async () => {
    mockResult.mockRejectedValue(new ApiError('unauthorized', 401));
    await open({ done: [doneItem(1)] });
    expect(screen.getByRole('header', { name: 'Couldn’t load what was added' })).toBeTruthy();
    expect(Haptics.impactAsync).not.toHaveBeenCalled();
    mockResult.mockResolvedValue(RESULT);
    await press('Try again');
    expect(screen.getByRole('header', { name: '12 orders added' })).toBeTruthy();
  });

  it('leads home when there is no batch', async () => {
    mockStore.state = queue();
    await renderScreen(<UploadDoneScreen />);
    expect(mockRedirect).toHaveBeenCalledWith({ href: '/' });
  });
});
