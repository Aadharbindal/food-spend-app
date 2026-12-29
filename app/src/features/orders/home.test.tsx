/** @jest-environment ./jest.skia-env.js */
import { onlineManager } from '@tanstack/react-query';
import { act, fireEvent, screen } from '@testing-library/react-native';
import { Dimensions, StyleSheet } from 'react-native';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';
import { doneItem, queueItem } from '@/features/upload/testing/queueItem';
import { ApiError } from '@/lib/errors';
import { amountsHidden } from '@/lib/amountsHidden';
import { saveBudget } from '@/lib/budget';
import { refetchOnForeground } from '@/lib/foreground';
import { mockAppState } from '@/lib/testing/appState';
import type { ShareNews } from '@/lib/shareNews';
import { news } from '@/lib/testing/news';
import type { QueueState } from '@/lib/uploadQueue';

import { HomeScreen } from './HomeScreen';
import { ORDERS_QUERY_KEY } from './queries';
import { invoice, listRow } from './testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  profile,
  reads,
  renderScreen,
  resetScreen,
  settle,
} from './testing/renderScreen';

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
const mockUploads = { state: {} as Partial<QueueState> };
jest.mock('@/lib/uploadQueue', () => ({
  useUploadQueue: () => ({
    items: [],
    adding: false,
    pausedUntil: null,
    stoppedBy: null,
    ...mockUploads.state,
  }),
}));
const mockShare = { news: null as ShareNews | null };
jest.mock('@/lib/shareIntake', () => ({
  readShareNews: () => mockShare.news,
  subscribeShareNews: () => () => undefined,
}));
jest.mock('./queries', () =>
  jest
    .requireActual<typeof import('./testing/renderScreen')>('./testing/renderScreen')
    .queriesModule(),
);
jest.mock('@/features/account/useProfile', () =>
  jest
    .requireActual<typeof import('./testing/renderScreen')>('./testing/renderScreen')
    .profileModule(),
);
jest.mock('expo-router', () =>
  jest
    .requireActual<typeof import('./testing/renderScreen')>('./testing/renderScreen')
    .routerModule(),
);

/** Home shows the numbers as of its last read, so the clock of the reads is set. */
const NOW = new Date('2026-12-23T06:30:00Z');

const LATEST = listRow({ id: 'a', ordered_at: '2026-12-22T11:10:00+00:00', fee_total: 3100 });
const ORDERS = [
  LATEST,
  listRow({
    id: 'b',
    merchant_name: null,
    first_item: 'Kitchen 42 Special',
    source_invoices: [invoice({ status: 'needs_review' })],
  }),
  listRow({ id: 'c', ordered_at: '2026-11-10T15:42:00+00:00', grand_total: 20000 }),
];
const LINE = {
  order_id: 'a',
  raw_name: 'Paneer Butter Masala',
  variant_raw: null,
  line_kind: 'item',
  unit_price: 33900,
} as const;

const setFontScale = (fontScale: number) =>
  Dimensions.set({ window: { ...Dimensions.get('window'), fontScale } });

beforeEach(() => {
  mockUploads.state = {};
  mockShare.news = null;
  secureItems.clear();
  setFontScale(1);
  jest.spyOn(Date, 'now').mockReturnValue(NOW.getTime());
  resetScreen();
  reads.orders.mockResolvedValue(ORDERS);
  reads.dishItems.mockResolvedValue([{ ...LINE, line_total: 33900 }]);
});
afterEach(async () => {
  await leaveScreen();
  onlineManager.setOnline(true);
  jest.restoreAllMocks();
});

/** The month the page is about: what the button at its top says. */
const monthShown = (name: string) => screen.getByRole('button', { name: `${name}, pick a month` });
const header = (name: string) => screen.getByRole('header', { name });

async function comeBack(app: ReturnType<typeof mockAppState>, at: string) {
  await act(async () => app.change('background'));
  jest.mocked(Date.now).mockReturnValue(Date.parse(at));
  await act(async () => app.change('active'));
  await settle();
}

/** Whether it, or anything it is in, is laid over the rest of the page. */
function floats(element: ReturnType<typeof screen.getByRole> | null): boolean {
  if (element === null) return false;
  const { position } = StyleSheet.flatten(element.props.style) ?? {};
  return position === 'absolute' || floats(element.parent);
}

async function pullEmpty() {
  const { refreshControl } = screen.getByTestId('screen-scroll').props;
  await act(async () => refreshControl.props.onRefresh());
  await settle();
}

describe('Home', () => {
  it('Home shows the empty state with the upload call to action for zero orders', async () => {
    reads.orders.mockResolvedValue([]);
    await renderScreen(<HomeScreen />);
    expect(header('Your plate is empty')).toBeOnTheScreen();
    const [add] = screen.getAllByRole('button', { name: 'Add invoices' });
    if (add) await fireEvent.press(add);
    expect(navigation.router.navigate).toHaveBeenCalledWith('/upload');
    // The user the guide is for: no invoice yet.
    await press('How to get your invoices', 'link');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/guide');
  });

  it('shows the month, what changed, the fees, the dishes and the order days', async () => {
    await renderScreen(<HomeScreen />);
    expect(monthShown('December')).toBeOnTheScreen();
    expect(screen.getByText('₹972')).toBeOnTheScreen();
    expect(screen.getByText('₹772 more than at this point in November')).toBeOnTheScreen();
    expect(screen.getByText('₹85')).toBeOnTheScreen();
    expect(screen.getByText('an order').parent).toHaveTextContent('₹486an order');
    await press('Number 1, Paneer Butter Masala, ₹339');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/dish',
      params: { dish: 'paneer butter masala' },
    });
    expect(screen.getByTestId('heatmap')).toBeOnTheScreen();
    expect(screen.getByTestId('spend-plates')).toBeOnTheScreen();
  });

  it('hangs a slip over the plate with what is worth knowing today, one at a time', async () => {
    await renderScreen(<HomeScreen />);
    const slip = () => screen.getByTestId('slip').props.accessibilityLabel;
    const first = slip();
    expect(first).toBe('₹772 more than November. At this point in the month');
    await saveBudget('user-a', 225000);
    await screen.unmount();
    await renderScreen(<HomeScreen />);
    await fireEvent.press(screen.getByTestId('slip'));
    expect(slip()).toBe('₹142 a day. Until 31 December, to stay in your budget');
  });

  describe('the month’s plate', () => {
    const plate = () => screen.getByLabelText(/^Spent /).props.accessibilityLabel;

    it('without a budget stands against the usual month, and offers to set one', async () => {
      await renderScreen(<HomeScreen />);
      expect(plate()).toBe('Spent ₹972 usually ₹200');
      expect(screen.getByText('Set a monthly budget')).toBeOnTheScreen();
      await press('Set, your monthly budget');
      expect(screen.getByText('Usually ₹200')).toBeOnTheScreen();
      const typed = () => screen.getByLabelText('Amount in rupees');
      expect(typed().props.value).toBe('200');
      await fireEvent.changeText(typed(), '0');
      expect(screen.getByText('At least ₹50')).toBeOnTheScreen();
      expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Less' })).toBeDisabled();
      await fireEvent.changeText(typed(), '100001');
      expect(screen.getByText('From ₹50 to ₹1,00,000 a month.')).toBeOnTheScreen();
      // The slider grows with a budget past its end.
      await fireEvent.changeText(typed(), '15000');
      expect(screen.getByText('₹15,000')).toBeOnTheScreen();
      await press('More');
      expect(typed().props.value).toBe('15050');
      expect(screen.getByText('₹20,000')).toBeOnTheScreen();
      await fireEvent.changeText(typed(), '2000');
      const { onAccessibilityAction } = screen.getByTestId('step-slider').props;
      await act(async () => onAccessibilityAction({ nativeEvent: { actionName: 'increment' } }));
      expect(typed().props.value).toBe('2500');
      expect(screen.getByText('About ₹83 a day')).toBeOnTheScreen();
      await press('More');
      expect(typed().props.value).toBe('2550');
      await press('Less');
      await fireEvent.changeText(typed(), '2250');
      await press('Save');
      expect(plate()).toBe('Spent ₹972 of ₹2,250');
      // The 23rd to the 31st: nine days.
      expect(screen.getByText('₹1,278 left')).toBeOnTheScreen();
      expect(screen.getByText('₹142 a day until 31 December')).toBeOnTheScreen();
    });

    it.each([
      [110000, '₹128 left', '88% used · ₹14 a day'],
      [97200, '₹0 left', 'Used up on 22 December'],
      [60000, '₹372 over', 'Used up on 22 December'],
    ])('with a budget of %i paise says “%s”', async (budget, left, standing) => {
      await saveBudget('user-a', budget);
      await renderScreen(<HomeScreen />);
      expect(screen.getByText(left)).toBeOnTheScreen();
      expect(screen.getByText(standing)).toBeOnTheScreen();
    });

    it('says how a month that is over went, and nothing for all months', async () => {
      await saveBudget('user-a', 50000);
      await renderScreen(<HomeScreen />);
      await press('December, pick a month');
      await press('November 2026, ₹200', 'radio');
      expect(screen.getByText('₹300 under')).toBeOnTheScreen();
      expect(screen.getByText('40% of the budget used in November')).toBeOnTheScreen();
      await press('November, pick a month');
      await press('All months together');
      expect(plate()).toBe('Spent ₹1,172');
      expect(screen.queryByText(/of the budget|monthly budget/)).toBeNull();
    });

    it('says in how many months the budget held', async () => {
      await saveBudget('user-a', 20000);
      await renderScreen(<HomeScreen />);
      expect(screen.getByText('Under budget in 1 of 1 month')).toBeOnTheScreen();
    });

    it('hides every amount but those somebody sets', async () => {
      amountsHidden.set(true);
      await saveBudget('user-a', 50000);
      await renderScreen(<HomeScreen />);
      expect(plate()).toBe('Spent ₹•••• of ₹••••');
      expect(screen.queryByText(/₹\d/)).toBeNull();
      await press('Change, your monthly budget');
      expect(screen.getByText('About ₹17 a day')).toBeOnTheScreen();
      amountsHidden.set(false);
    });

    it('can lose its budget again', async () => {
      await saveBudget('user-a', 500000);
      await renderScreen(<HomeScreen />);
      await press('Change, your monthly budget');
      await press('Remove');
      expect(screen.getByText('Set a monthly budget')).toBeOnTheScreen();
    });
  });

  it('gives a tip about the dish that costs most lately', async () => {
    const often = Array.from({ length: 3 }, (_, index) => listRow({ id: `often-${index}` }));
    reads.orders.mockResolvedValue(often);
    reads.dishItems.mockResolvedValue(
      often.map(({ id }) => ({ ...LINE, order_id: id, line_total: 30000 })),
    );
    await renderScreen(<HomeScreen />);
    await press('One Paneer Butter Masala less a month keeps about ₹3,600 a year');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/dish',
      params: { dish: 'paneer butter masala' },
    });
  });

  it('is about the month picked on the chart', async () => {
    await renderScreen(<HomeScreen />);
    const { onAccessibilityAction } = screen.getByTestId('spend-plates').props;
    await act(async () => onAccessibilityAction({ nativeEvent: { actionName: 'decrement' } }));
    expect(monthShown('November')).toBeOnTheScreen();
    expect(screen.getByText('Your first month with orders')).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'Orders in November' })).toBeOnTheScreen();
  });

  it('greets the user, and leads to their account', async () => {
    await renderScreen(<HomeScreen />);
    await press('Good afternoon, Asha. Your account');
    expect(navigation.router.navigate).toHaveBeenCalledWith('/account');
    await screen.unmount();
    profile.name = null;
    await renderScreen(<HomeScreen />);
    expect(screen.getByRole('button', { name: 'Good afternoon. Your account' })).toBeOnTheScreen();
  });

  it('is about the month picked, and about all of them when asked', async () => {
    await renderScreen(<HomeScreen />);
    await press('December, pick a month');
    await press('November 2026, ₹200', 'radio');
    expect(monthShown('November')).toBeOnTheScreen();
    expect(screen.getByText('Your first month with orders')).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'Orders in November' })).toBeOnTheScreen();
    expect(screen.getAllByRole('button', { name: /^Dum Pukht House/ })).toHaveLength(1);
    await press('November, pick a month');
    await press('All months together');
    expect(monthShown('All months')).toBeOnTheScreen();
    expect(screen.getByText('₹1,172')).toBeOnTheScreen();
    expect(screen.getByText('Since November 2026')).toBeOnTheScreen();
    expect(screen.queryByTestId('heatmap')).toBeNull();
    expect(header('Latest orders')).toBeOnTheScreen();
  });

  it('is on the new month and has read again when the user comes back days later', async () => {
    const app = mockAppState();
    const stop = refetchOnForeground();
    await renderScreen(<HomeScreen />);
    await comeBack(app, '2027-01-02T06:30:00Z');
    expect(monthShown('January')).toBeOnTheScreen();
    expect(screen.getByText('The same as at this point in December')).toBeOnTheScreen();
    expect(reads.orders).toHaveBeenCalledTimes(2);
    expect(reads.dishItems).toHaveBeenCalledTimes(2);
    stop();
  });

  it('is on the new month also when the user comes back offline', async () => {
    const app = mockAppState();
    const stop = refetchOnForeground();
    await renderScreen(<HomeScreen />);
    reads.orders.mockRejectedValue(new ApiError('network', 0));
    reads.dishItems.mockRejectedValue(new ApiError('network', 0));
    await comeBack(app, '2027-01-02T06:30:00Z');
    expect(monthShown('January')).toBeOnTheScreen();
    expect(screen.getByText('–')).toBeOnTheScreen(); // no average without an order
    expect(screen.getByText(/^Offline\. Showing what was saved 23 Dec/)).toBeOnTheScreen();
    stop();
  });

  it('asks no more for a look at a bill the user corrected', async () => {
    reads.orders.mockResolvedValue([
      listRow({
        source_invoices: [invoice({ status: 'needs_review' })],
        corrected_at: '2026-12-20T10:00:00+00:00',
      }),
    ]);
    await renderScreen(<HomeScreen />);
    expect(screen.queryByText('Check this bill')).toBeNull();
    expect(screen.getByText('₹53.60 fees')).toBeOnTheScreen();
  });

  it('reads the empty plate again when pulled down, and says when it is offline', async () => {
    reads.orders.mockResolvedValue([]);
    await renderScreen(<HomeScreen />);
    reads.orders.mockRejectedValue(new ApiError('network', 0));
    await pullEmpty();
    expect(screen.getByText(/^Offline\. Showing what was saved/)).toBeOnTheScreen();
    reads.orders.mockResolvedValue(ORDERS);
    await pullEmpty();
    expect(monthShown('December')).toBeOnTheScreen();
  });

  it('tells a user whose session ended to sign in, not that we failed', async () => {
    reads.orders.mockRejectedValue(new ApiError('unauthorized', 401));
    await renderScreen(<HomeScreen />);
    expect(screen.getByText('Sign in again to continue. Your data is safe.')).toBeOnTheScreen();
  });

  it('lists the latest orders, flags a bill to check, and opens one', async () => {
    await renderScreen(<HomeScreen />);
    expect(screen.getByText('₹31 fees')).toBeOnTheScreen();
    expect(screen.getByText('Check this bill')).toBeOnTheScreen();
    await press('Unknown place, 18 Dec · Kitchen 42 Special, ₹486, Check this bill');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/order/[id]',
      params: { id: 'b' },
    });
    await press('Add invoices');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/upload');
  });

  it('shows five orders and leads to all of them, or to those of the month picked', async () => {
    reads.orders.mockResolvedValue(
      Array.from({ length: 40 }, (_, index) => listRow({ id: `order-${index}` })),
    );
    await renderScreen(<HomeScreen />);
    expect(screen.getAllByRole('button', { name: /^Dum Pukht House/ })).toHaveLength(5);
    await press('See all 40', 'link');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith({
      pathname: '/orders',
      params: { month: 'all', visit: expect.any(String) },
    });
  });

  it('DishCard and OrderRow truncate long names to one line', async () => {
    const long = 'The Extraordinarily Long Restaurant Name of Old Jaipur and Sons, Vaishali Nagar';
    const dish = 'Paneer Butter Masala with Extra Butter Garlic Naan and Jeera Rice Combo';
    reads.orders.mockResolvedValue([{ ...LATEST, merchant_name: long }]);
    reads.dishItems.mockResolvedValue([{ ...LINE, raw_name: dish, line_total: 100 }]);
    await renderScreen(<HomeScreen />);
    expect(screen.getByText(long).props.numberOfLines).toBe(1);
    expect(screen.getByText(dish).props.numberOfLines).toBe(1);
  });

  it('shows the shape of the page while loading, never a zero', async () => {
    reads.orders.mockReturnValue(new Promise(() => undefined));
    await renderScreen(<HomeScreen />);
    expect(screen.getByLabelText('Loading your orders')).toBeOnTheScreen();
    expect(screen.queryByText('₹0')).toBeNull();
    // The way to "Sign out", however long the read takes.
    await press('Account', 'tab');
    expect(navigation.router.navigate).toHaveBeenCalledWith('/account');
  });

  it('says so when the orders cannot be loaded, and tries again', async () => {
    reads.orders.mockRejectedValue(new ApiError('unexpected', 400));
    await renderScreen(<HomeScreen />);
    expect(header('Couldn’t load your orders')).toBeOnTheScreen();
    // In the flow of the page: large text must not push the message under the menu.
    expect(floats(screen.getByRole('tab', { name: 'Account' }))).toBe(false);
    reads.orders.mockResolvedValue(ORDERS);
    await press('Try again');
    expect(monthShown('December')).toBeOnTheScreen();
  });

  it('keeps saved orders readable offline, and says how old they are', async () => {
    reads.orders.mockRejectedValue(new ApiError('network', 0));
    reads.dishItems.mockRejectedValue(new ApiError('network', 0));
    await renderScreen(<HomeScreen />, (client) =>
      client.setQueryData(ORDERS_QUERY_KEY, ORDERS, {
        updatedAt: Date.parse('2026-12-22T15:42:00Z'),
      }),
    );
    expect(screen.getByText('Offline. Showing what was saved 22 Dec · 9:12 PM.')).toBeOnTheScreen();
    expect(screen.getByText('₹972')).toBeOnTheScreen();
    // The dishes were never read: only they are missing.
    expect(screen.getByText('Your top dishes couldn’t be loaded.')).toBeOnTheScreen();
  });

  it('the offline banner shows when the connection drops and cached orders stay visible', async () => {
    await renderScreen(<HomeScreen />);
    expect(screen.queryByText(/^Offline/)).toBeNull();
    await act(async () => onlineManager.setOnline(false));
    expect(screen.getByText(/^Offline\. Showing what was saved 23 Dec/)).toBeOnTheScreen();
    expect(screen.getByText('₹972')).toBeOnTheScreen();
    expect(reads.orders).toHaveBeenCalledTimes(1);

    await act(async () => onlineManager.setOnline(true));
    await settle();
    expect(screen.queryByText(/^Offline/)).toBeNull();
    expect(reads.orders).toHaveBeenCalledTimes(2);
  });

  it('handles a month without orders and an order that cost nothing', async () => {
    reads.orders.mockResolvedValue([
      listRow({ ordered_at: '2026-11-10T15:42:00+00:00', grand_total: 0, fee_total: 0 }),
    ]);
    reads.dishItems.mockResolvedValue([]);
    await renderScreen(<HomeScreen />);
    expect(monthShown('December')).toBeOnTheScreen();
    expect(screen.getByText('The same as at this point in November')).toBeOnTheScreen();
    expect(screen.queryByText('Top dishes')).toBeNull();
  });

  describe('the files on the upload list', () => {
    const failed = queueItem({ state: 'failed' });
    const waiting = [queueItem(), queueItem(), queueItem({ state: 'uploading' })];
    const offline = new ApiError('network', 0);

    it.each<[string, Partial<QueueState>]>([
      ['Adding 3 invoices.', { items: waiting }],
      ['3 invoices waiting. Can’t reach Spendish.', { items: waiting, stoppedBy: offline }],
      [
        '3 invoices waiting. Our server isn’t answering.',
        { items: waiting, stoppedBy: new ApiError('unexpected', 502) },
      ],
      [
        '3 invoices waiting. Paused until 25 Dec · 10:42 PM.',
        { items: waiting, pausedUntil: new Date('2026-12-25T17:12:00Z') },
      ],
      ['Adding 3 invoices. 1 file couldn’t be added.', { items: [...waiting, failed] }],
      ['1 file couldn’t be added.', { items: [failed] }],
      ['Getting your files ready.', { adding: true }],
    ])('says “%s” and leads to them', async (text, state) => {
      mockUploads.state = state;
      await renderScreen(<HomeScreen />);
      const name = `${text} See`;
      await press(name);
      expect(navigation.router.navigate).toHaveBeenCalledWith('/upload');
      // In the page, so never over the button.
      expect(floats(screen.getByRole('button', { name }))).toBe(false);
    });

    it('says it on the empty plate too, and when the orders cannot be loaded', async () => {
      mockUploads.state = { items: waiting, stoppedBy: offline };
      const name = '3 invoices waiting. Can’t reach Spendish. See';
      reads.orders.mockResolvedValue([]);
      await renderScreen(<HomeScreen />);
      expect(header('Your plate is empty')).toBeOnTheScreen();
      expect(screen.getByRole('button', { name })).toBeOnTheScreen();
      await screen.unmount();
      reads.orders.mockRejectedValue(offline);
      await renderScreen(<HomeScreen />);
      expect(header('Couldn’t load your orders')).toBeOnTheScreen();
      expect(screen.getByRole('button', { name })).toBeOnTheScreen();
    });

    it.each([
      [{ unreadable: 1 }, {}, 'A shared PDF couldn’t be opened. See'],
      [{ unreadable: 3 }, {}, '3 shared PDFs couldn’t be opened. See'],
      [{ known: 1 }, {}, 'A PDF was shared before, so it wasn’t added again. See'],
      [{ known: 3 }, {}, '3 PDFs were shared before, so they weren’t added again. See'],
      [
        { unreadable: 1 },
        { items: [failed] },
        '1 file couldn’t be added. A shared PDF couldn’t be opened. See',
      ],
    ])('tells of shared files it did not take (%j), and leads on', async (more, state, name) => {
      mockShare.news = news(more);
      mockUploads.state = state;
      await renderScreen(<HomeScreen />);
      expect(navigation.router.navigate).not.toHaveBeenCalled();
      await press(name);
      expect(navigation.router.navigate).toHaveBeenCalledWith('/upload');
    });

    it('says nothing when every file is in', async () => {
      mockUploads.state = { items: [doneItem(1)] };
      await renderScreen(<HomeScreen />);
      expect(screen.queryByText(/waiting|Adding|couldn’t be added/)).toBeNull();
    });
  });

  it('keeps room above the month only for a notice', async () => {
    await renderScreen(<HomeScreen />);
    const room = () => StyleSheet.flatten(notices().parent?.props.style).paddingVertical;
    const notices = () => screen.getByTestId('home-notices');
    const measure = (height: number) =>
      act(async () =>
        notices().props.onLayout({ nativeEvent: { layout: { x: 0, y: 0, width: 336, height } } }),
      );
    await measure(0);
    expect(room()).toBeUndefined();
    await measure(48);
    expect(room()).toBeGreaterThan(0);
  });

  it('shows no scroll bar', async () => {
    await renderScreen(<HomeScreen />);
    expect(screen.getByTestId('home-scroll').props.showsVerticalScrollIndicator).toBe(false);
  });

  it('reads everything again when pulled down', async () => {
    await renderScreen(<HomeScreen />);
    const { refreshControl } = screen.getByTestId('home-scroll').props;
    // On a phone it stops the spinner while the read still runs.
    expect(refreshControl.props).not.toHaveProperty('progressViewOffset');
    await act(async () => refreshControl.props.onRefresh());
    await settle();
    expect(reads.orders).toHaveBeenCalledTimes(2);
    expect(reads.dishItems).toHaveBeenCalledTimes(2);
  });

  it('keeps the menu in reach over the page', async () => {
    await renderScreen(<HomeScreen />);
    expect(screen.getByRole('tab', { name: 'Home' })).toBeSelected();
    expect(floats(screen.getByRole('button', { name: 'Add invoices' }))).toBe(true);
    await press('Home', 'tab');
    expect(navigation.router.navigate).not.toHaveBeenCalled();
    await press('Insights', 'tab');
    expect(navigation.router.navigate).toHaveBeenCalledWith('/insights');
  });

  it.each([
    ['beside the name at 1.15', 1.15, 1],
    // The value Android gives for its 1.3 setting: a 32-bit float, just under 1.3.
    ['under the name at 1.3, so the name keeps its room', Math.fround(1.3), 2],
    ['under the name at 2', 2, 2],
  ])('puts the amount %s', async (_, fontScale, nameLines) => {
    setFontScale(fontScale);
    await renderScreen(<HomeScreen />);
    expect(screen.getAllByText('Dum Pukht House')[0]?.props.numberOfLines).toBe(nameLines);
  });

  it('gives every row a target of at least 48 dp', async () => {
    await renderScreen(<HomeScreen />);
    const [row] = screen.getAllByRole('button', { name: /^Dum Pukht House/ });
    expect(StyleSheet.flatten(row?.props.style).minHeight).toBeGreaterThanOrEqual(48);
  });
});
