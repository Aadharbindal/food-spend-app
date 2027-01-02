/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, screen } from '@testing-library/react-native';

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
import { indiaDayNumber } from '@/lib/format';
import { readGoal, saveGoal } from '@/lib/goal';

import { feeParts } from './feeParts';
import { InsightsScreen } from './InsightsScreen';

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
jest.mock('@/features/upload/UploadsLine', () => ({ UploadsLine: () => null }));
jest.mock('@/features/orders/queries', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .queriesModule(),
);
jest.mock('@/features/account/useProfile', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .profileModule(),
);
jest.mock('expo-router', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .routerModule(),
);

const NOW = Date.parse('2026-12-23T06:30:00Z');
const DAY = 24 * 60 * 60 * 1000;
/** One order of ₹500 with ₹50 in fees every other day, for 90 days. */
const ORDERS = Array.from({ length: 45 }, (_, index) =>
  listRow({
    id: `order-${index}`,
    ordered_at: new Date(NOW - index * 2 * DAY).toISOString(),
    grand_total: 50000,
    fee_total: 5000,
  }),
);
const fee = (order_id: string, kind: 'delivery' | 'platform' | 'packaging', amount: number) => ({
  order_id,
  kind,
  label_raw: '',
  amount,
});

const ITEMS = ORDERS.slice(0, 5).map(({ id }) => ({
  order_id: id,
  raw_name: 'Chicken Biryani',
  variant_raw: null,
  line_kind: 'item' as const,
  line_total: 30000,
  unit_price: 30000,
}));

beforeEach(() => {
  jest.spyOn(Date, 'now').mockReturnValue(NOW);
  resetScreen();
  secureItems.clear();
  reads.orders.mockResolvedValue(ORDERS);
  reads.dishItems.mockResolvedValue(ITEMS);
  reads.fees.mockResolvedValue([fee('order-0', 'delivery', 3000), fee('order-1', 'platform', 900)]);
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

const slide = async (actionName: 'increment' | 'decrement') => {
  const { onAccessibilityAction } = screen.getByRole('adjustable').props;
  await act(async () => onAccessibilityAction({ nativeEvent: { actionName } }));
};

describe('Insights', () => {
  it('says what ordering less often saves, for as many times less as the user wants', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('Order one time less a week')).toBeOnTheScreen();
    expect(screen.getByText('₹26,000')).toBeOnTheScreen();
    await slide('decrement');
    expect(screen.getByText('Order 2 times less a week')).toBeOnTheScreen();
    expect(screen.getByText('₹52,000')).toBeOnTheScreen();
    await slide('decrement');
    await slide('decrement');
    expect(screen.getByText('Stop ordering in')).toBeOnTheScreen();
    for (let step = 0; step < 4; step += 1) await slide('increment');
    expect(screen.getByText('Order as often as now')).toBeOnTheScreen();
  });

  it('makes what the slider says the goal, and takes it away again', async () => {
    await renderScreen(<InsightsScreen />);
    await press('Make it my goal');
    expect(screen.getByText(/^Your goal: 3 orders a week$/)).toBeOnTheScreen();
    expect(screen.getByText(/The first week that counts is the one from 28 Dec/)).toBeOnTheScreen();
    expect(screen.getByText('2 orders so far, 1 left')).toBeOnTheScreen();
    expect(await readGoal('user-a')).toMatchObject({ target: 3, times: 4, perOrder: 50000 });
    await press('Change goal');
    await press('Keep my goal');
    expect(screen.queryByRole('adjustable')).toBeNull();
    await press('Change goal');
    await press('Remove my goal');
    expect(screen.getByRole('button', { name: 'Make it my goal' })).toBeOnTheScreen();
    expect(await readGoal('user-a')).toBeUndefined();
  });

  it('cannot make ordering as often as now a goal', async () => {
    await renderScreen(<InsightsScreen />);
    await slide('increment');
    expect(screen.getByRole('button', { name: 'Make it my goal' })).toBeDisabled();
  });

  it('shows what the goal has saved in the weeks that are over', async () => {
    const from = indiaDayNumber(Date.parse('2026-12-07T12:00:00+05:30'));
    await saveGoal('user-a', { unit: 'week', times: 5, perOrder: 50000, target: 3, from });
    await renderScreen(<InsightsScreen />);
    // 4 orders, then 3.
    expect(screen.getByText('₹1,500')).toBeOnTheScreen();
    expect(screen.getByText('saved in 2 weeks')).toBeOnTheScreen();
    expect(screen.getByText('4 orders')).toBeOnTheScreen();
    expect(screen.getByText('14 Dec')).toBeOnTheScreen();
  });

  it('says so when the phone cannot keep the goal', async () => {
    await renderScreen(<InsightsScreen />);
    jest.spyOn(secureItems, 'set').mockImplementationOnce(() => {
      throw new Error('full');
    });
    await press('Make it my goal');
    expect(screen.getByText(/couldn’t be saved on this phone/)).toBeOnTheScreen();
    expect(screen.getByRole('adjustable')).toBeOnTheScreen();
  });

  it('leads to the week', async () => {
    await renderScreen(<InsightsScreen />);
    await press(/^Your week/);
    expect(navigation.router.navigate).toHaveBeenCalledWith('/week');
  });

  it('has nothing to say about somebody who hardly orders', async () => {
    reads.orders.mockResolvedValue(ORDERS.slice(0, 1));
    await renderScreen(<InsightsScreen />);
    expect(screen.queryByRole('adjustable')).toBeNull();
    expect(screen.getByText(/not ordered often enough lately/)).toBeOnTheScreen();
  });

  it('shows the fees of a month by kind, and of another one', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('₹600')).toBeOnTheScreen();
    expect(screen.getByText('10% of what you paid, ₹50 an order')).toBeOnTheScreen();
    expect(screen.getByText('Delivery fee')).toBeOnTheScreen();
    expect(screen.getByText('Platform fee')).toBeOnTheScreen();
    await press('December, pick a month');
    expect(screen.queryByRole('button', { name: 'All months together' })).toBeNull();
    await press(/^November 2026/, 'radio');
    expect(screen.getByText('₹750')).toBeOnTheScreen();
  });

  it('still shows the sum when what the fees were for cannot be read', async () => {
    reads.fees.mockRejectedValue(new ApiError('unexpected', 400));
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('₹600')).toBeOnTheScreen();
    expect(screen.getByText('What the fees were for couldn’t be loaded.')).toBeOnTheScreen();
  });

  it('counts the orders of each weekday, for screen readers too', async () => {
    reads.orders.mockResolvedValue([listRow({ ordered_at: '2026-12-18T15:42:00+00:00' })]);
    await renderScreen(<InsightsScreen />);
    expect(screen.getByLabelText('Friday, 1 order')).toBeOnTheScreen();
    expect(screen.getByLabelText('Sunday, 0 orders')).toBeOnTheScreen();
  });

  it('says what the orders of a tapped weekday cost', async () => {
    reads.orders.mockResolvedValue([
      listRow({ ordered_at: '2026-12-18T15:42:00+00:00', grand_total: 40000 }),
    ]);
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('Fridays: 1 order, ₹400 each on average')).toBeOnTheScreen();
    await press('Sunday, 0 orders');
    expect(screen.getByText('Sundays: 0 orders')).toBeOnTheScreen();
  });

  it('shows how the month goes, and the day under a finger', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('By 23 December')).toBeOnTheScreen();
    expect(screen.getByText(/December ends at about/)).toBeOnTheScreen();
    const chart = screen.getByTestId('run-chart');
    await act(async () =>
      chart.props.onLayout({ nativeEvent: { layout: { x: 0, y: 0, width: 324, height: 126 } } }),
    );
    const { onTouchStart, onTouchEnd } = screen.getByTestId('run-chart').props;
    await act(async () => onTouchStart({ nativeEvent: { locationX: 12 } }));
    expect(screen.getByText('By 1 December')).toBeOnTheScreen();
    await act(async () => onTouchEnd());
    expect(screen.getByText('By 23 December')).toBeOnTheScreen();
  });

  it('says where the money went, and leads there', async () => {
    await renderScreen(<InsightsScreen />);
    await press('Dum Pukht House, 12 orders, ₹6,000');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/orders',
      params: { month: '2026-12', find: 'Dum Pukht House', visit: expect.any(String) },
    });
    await press('Dishes');
    await press('Chicken Biryani, 5 orders, ₹1,500');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/dish',
      params: { dish: 'chicken biryani' },
    });
    await press('Chicken Biryani, 5 times in 90 days, ₹3,600');
    expect(navigation.router.navigate).toHaveBeenCalledTimes(3);
  });

  it('says which cities it went to, once there are two', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.queryByRole('button', { name: 'Cities' })).toBeNull();
    await leaveScreen();
    reads.orders.mockResolvedValue(
      ORDERS.map((order, index) => ({
        ...order,
        merchant_city: index === 0 ? null : index < 4 ? 'Udaipur' : 'Jaipur',
      })),
    );
    await renderScreen(<InsightsScreen />);
    await press('Cities');
    await press('Udaipur, 3 orders, ₹1,500');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/orders',
      params: { month: '2026-12', city: 'Udaipur', visit: expect.any(String) },
    });
    expect(screen.getByLabelText('City not known, 1 order, ₹500')).not.toHaveProp('onClick');
  });

  it('adds up the discounts of a month, and leads to them', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.queryByRole('header', { name: 'Discounts' })).toBeNull();
    await leaveScreen();
    reads.orders.mockResolvedValue(
      ORDERS.map((order, index) => ({ ...order, discount_total: index < 2 ? -10000 : 0 })),
    );
    await renderScreen(<InsightsScreen />);
    expect(screen.getByRole('header', { name: 'Discounts' })).toBeOnTheScreen();
    expect(screen.getByText('saved on 2 of 12 orders')).toBeOnTheScreen();
    expect(screen.getByText('Discounts took off')).toBeOnTheScreen();
    await press('Dum Pukht House, 2 of 12 orders, ₹200');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/orders',
      params: {
        month: '2026-12',
        find: 'Dum Pukht House',
        discount: '1',
        visit: expect.any(String),
      },
    });
  });

  it('says so when the dishes cannot be read', async () => {
    reads.dishItems.mockRejectedValue(new ApiError('unexpected', 400));
    await renderScreen(<InsightsScreen />);
    await press('Dishes');
    expect(screen.getByText('Your dishes couldn’t be loaded.')).toBeOnTheScreen();
    expect(screen.queryByText('One time less a month')).toBeNull();
  });

  it('compares the fees of small and large orders', async () => {
    reads.orders.mockResolvedValue([
      ...ORDERS,
      ...ORDERS.slice(0, 3).map((order) => ({
        ...order,
        id: `small-${order.id}`,
        grand_total: 20000,
      })),
    ]);
    await renderScreen(<InsightsScreen />);
    expect(screen.getByText('Small orders pay more in fees')).toBeOnTheScreen();
    expect(screen.getByLabelText('Under ₹250, 3 orders, 25%')).toBeOnTheScreen();
  });

  it('opens the most expensive order, and knows the longest break', async () => {
    await renderScreen(<InsightsScreen />);
    expect(screen.getByLabelText(/^Longest break: 1 day, /)).toBeOnTheScreen();
    await fireEvent.press(screen.getByRole('button', { name: /^Most expensive order/ }));
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/order/[id]',
      params: { id: 'order-0' },
    });
  });

  it('reads again when pulled down', async () => {
    await renderScreen(<InsightsScreen />);
    const { refreshControl } = screen.getByTestId('insights-scroll').props;
    await act(async () => refreshControl.props.onRefresh());
    await settle();
    expect(reads.orders).toHaveBeenCalledTimes(2);
    expect(reads.fees).toHaveBeenCalledTimes(2);
  });

  it('shows the way to the first invoice while there are no orders', async () => {
    reads.orders.mockResolvedValue([]);
    await renderScreen(<InsightsScreen />);
    expect(screen.getByRole('header', { name: 'Your plate is empty' })).toBeOnTheScreen();
  });
});

describe('feeParts', () => {
  const labelled = (label_raw: string, amount: number) => ({
    order_id: 'a',
    kind: 'other' as const,
    label_raw,
    amount,
  });

  it('adds up each kind over the orders asked for, the largest first', () => {
    const charges = [
      fee('a', 'platform', 900),
      fee('b', 'delivery', 3000),
      fee('b', 'platform', 900),
      fee('c', 'packaging', 5000),
      fee('a', 'packaging', 5),
    ];
    expect(feeParts(charges, new Set(['a', 'b']))).toEqual([
      { name: 'Delivery fee', total: 3000 },
      { name: 'Platform fee', total: 1800 },
    ]);
  });

  it('puts the small ones together when there are many', () => {
    const many = ['One', 'Two', 'Three', 'Four', 'Five'].map((name, index) =>
      labelled(name, 500 - index * 100),
    );
    const parts = feeParts(many, new Set(['a']));
    expect(parts).toHaveLength(4);
    expect(parts[3]).toEqual({ name: 'Other fees', total: 300 });
  });
});
