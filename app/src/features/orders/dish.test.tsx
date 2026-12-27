/** @jest-environment ./jest.skia-env.js */
import { act, screen } from '@testing-library/react-native';

import { ApiError } from '@/lib/errors';
import type { ItemRow } from '@/lib/summary';

import { DishScreen } from './DishScreen';
import { listRow } from './testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  reads,
  renderScreen,
  resetScreen,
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
jest.mock('@/lib/supabase', () => ({ supabase: {} }));
jest.mock('@/features/upload/UploadsLine', () => ({ UploadsLine: () => null }));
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

const line = (
  order_id: string,
  unit_price: number,
  variant_raw: string | null = null,
): ItemRow => ({
  order_id,
  raw_name: 'Chicken Biryani',
  variant_raw,
  line_kind: 'item',
  unit_price,
  line_total: unit_price,
});
const row = (id: string, day: string, merchant_name: string) =>
  listRow({ id, merchant_name, ordered_at: `${day}T11:10:00+00:00` });

beforeEach(() => {
  jest.spyOn(Date, 'now').mockReturnValue(Date.parse('2026-12-23T06:30:00Z'));
  resetScreen();
  reads.orders.mockResolvedValue([
    row('c', '2026-12-20', 'Royal Handi'),
    row('b', '2026-11-10', 'Dum Pukht House'),
    row('a', '2026-10-05', 'Royal Handi'),
  ]);
  reads.dishItems.mockResolvedValue([line('a', 30000), line('b', 32000), line('c', 34000)]);
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

const show = () => renderScreen(<DishScreen dish="chicken biryani" />);

describe('Dish', () => {
  it('says how much, how often, what less would save, and where from', async () => {
    await show();
    expect(screen.getByRole('header', { name: 'Chicken Biryani' })).toBeOnTheScreen();
    expect(screen.getByText('₹960')).toBeOnTheScreen();
    expect(screen.getByText(/^3 times since October · last on 20 Dec/)).toBeOnTheScreen();
    expect(screen.getByText('₹3,840 saved in a year')).toBeOnTheScreen();
    expect(screen.getByText('Royal Handi')).toBeOnTheScreen();
    expect(screen.getByText('₹320 on average')).toBeOnTheScreen();
    await press('Back');
    expect(navigation.router.back).toHaveBeenCalled();
  });

  it('shows how the price of a plate moved, and that of a month under the finger', async () => {
    await show();
    expect(screen.getByText('₹340 in December')).toBeOnTheScreen();
    expect(screen.getByText('₹40 up')).toBeOnTheScreen();
    const chart = screen.getByTestId('spend-chart');
    expect(chart.props.accessibilityLabel).toMatch(/^Price of a plate by month: /);
    await act(async () =>
      chart.props.onAccessibilityAction({ nativeEvent: { actionName: 'decrement' } }),
    );
    expect(screen.getByText('₹320 in November')).toBeOnTheScreen();
  });

  it.each([
    [[30000, 28000], '₹20 down'],
    [[30000, 30000], 'Unchanged since October'],
  ])('tells a price that did not go up (%j)', async ([first = 0, last = 0], text) => {
    reads.dishItems.mockResolvedValue([line('a', first), line('c', last)]);
    await show();
    expect(screen.getByText(text)).toBeOnTheScreen();
  });

  it('names the size it prices, and draws no chart or saving for a single order', async () => {
    reads.dishItems.mockResolvedValue([line('c', 34000, 'Half')]);
    await show();
    expect(screen.getByText(/^Once, on 20 Dec/)).toBeOnTheScreen();
    expect(screen.getByText('₹340 in December · Half')).toBeOnTheScreen();
    expect(screen.queryByTestId('spend-chart')).toBeNull();
    expect(screen.queryByText(/saved in a year/)).toBeNull();
  });

  it('leads back from a dish that is in no order', async () => {
    reads.dishItems.mockResolvedValue([]);
    await show();
    expect(screen.getByText('This dish is no longer here')).toBeOnTheScreen();
    await press('Back');
    expect(navigation.router.back).toHaveBeenCalled();
  });

  it('says so when it cannot be read, and tries again', async () => {
    const read = await reads.dishItems();
    reads.dishItems.mockRejectedValue(new ApiError('unexpected', 400));
    await show();
    expect(screen.getByText('Couldn’t load the dish')).toBeOnTheScreen();
    reads.dishItems.mockResolvedValue(read);
    await press('Try again');
    expect(screen.getByRole('header', { name: 'Chicken Biryani' })).toBeOnTheScreen();
  });
});
