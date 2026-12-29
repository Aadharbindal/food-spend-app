/** @jest-environment ./jest.skia-env.js */
import { fireEvent, screen } from '@testing-library/react-native';
import { Keyboard, StyleSheet, type EmitterSubscription, type ViewStyle } from 'react-native';
import { act, useState } from 'react';

import { ApiError } from '@/lib/errors';
import type { ItemRow } from '@/lib/summary';

import { OrdersScreen } from './OrdersScreen';
import { invoice, listRow } from './testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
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

const line = (order_id: string, raw_name: string, line_total: number): ItemRow => ({
  order_id,
  raw_name,
  variant_raw: null,
  line_kind: 'item',
  unit_price: line_total,
  line_total,
});
const row = (id: string, merchant_name: string, day: string, grand_total: number, dish: string) =>
  listRow({
    id,
    merchant_name,
    ordered_at: `${day}T11:10:00+00:00`,
    grand_total,
    first_item: dish,
    fee_total: 3100,
  });

beforeEach(() => {
  jest.spyOn(Date, 'now').mockReturnValue(Date.parse('2026-12-23T06:30:00Z'));
  resetScreen();
  reads.orders.mockResolvedValue([
    row('a', 'Royal Handi', '2026-12-20', 48600, 'Chicken Biryani'),
    row('b', 'Dosa Corner', '2026-12-10', 20000, 'Masala Dosa'),
    row('c', 'Biryani Blues', '2026-11-05', 90000, 'Kebab'),
  ]);
  reads.dishItems.mockResolvedValue([
    line('a', 'Chicken Biryani', 34000),
    line('b', 'Masala Dosa', 15000),
    line('c', 'Kebab', 80000),
  ]);
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

/** How far down the list draws a row; it reuses rows, so their order in the tree says nothing. */
function top(element: ReturnType<typeof screen.getByRole> | null): number {
  if (element === null) return 0;
  const style = StyleSheet.flatten(element.props.style as ViewStyle) ?? {};
  return style.position === 'absolute' ? Number(style.top) : top(element.parent);
}

const shown = () =>
  screen
    .getAllByRole('button', { name: /₹.*(fees|of ₹)/ })
    .sort((a, b) => top(a) - top(b))
    .map(({ props }) => (props.accessibilityLabel as string).split(',')[0]);
const search = async (text: string) => {
  await fireEvent.changeText(screen.getByLabelText('Search dishes and restaurants'), text);
  await settle();
};

describe('Orders', () => {
  it('lists every order under its month, without a sum nobody asked for', async () => {
    await renderScreen(<OrdersScreen />);
    expect(screen.getByRole('header', { name: 'December 2026' })).toBeOnTheScreen();
    expect(screen.getByRole('header', { name: 'November 2026' })).toBeOnTheScreen();
    expect(shown()).toEqual(['Royal Handi', 'Dosa Corner', 'Biryani Blues']);
    expect(screen.queryByText(/on average/)).toBeNull();
  });

  it('finds a dish, and says what it cost of each order and altogether', async () => {
    await renderScreen(<OrdersScreen />);
    await search('Biryani');
    expect(shown()).toEqual(['Royal Handi', 'Biryani Blues']);
    expect(screen.getByText('on biryani')).toBeOnTheScreen();
    expect(screen.getByText('1 time')).toBeOnTheScreen();
    await press('Royal Handi, 20 Dec · Chicken Biryani, ₹340, of ₹486');
    expect(navigation.router.navigate).toHaveBeenCalledWith({
      pathname: '/order/[id]',
      params: { id: 'a' },
    });
    await press('Clear search');
    expect(shown()).toHaveLength(3);
  });

  it('shows only the month in its address, and changes it there', async () => {
    navigation.params = { month: '2026-11' };
    await renderScreen(<OrdersScreen />);
    expect(shown()).toEqual(['Biryani Blues']);
    expect(screen.getByText('altogether')).toBeOnTheScreen();
    await press('November, pick a month');
    await press('December 2026, ₹686', 'radio');
    expect(navigation.router.setParams).toHaveBeenCalledWith({ month: '2026-12' });
  });

  it('starts afresh when Home leads to all orders again', async () => {
    let visitAgain = () => undefined as void;
    function Route() {
      const [, draw] = useState(0);
      visitAgain = () => draw((times) => times + 1);
      return <OrdersScreen />;
    }
    await renderScreen(<Route />);
    await search('Biryani');
    expect(shown()).toHaveLength(2);
    navigation.params = { month: 'all', visit: '2' };
    await act(async () => visitAgain());
    await settle();
    expect(shown()).toHaveLength(3);
  });

  it('looks for the name in its address', async () => {
    navigation.params = { month: 'all', find: 'Dosa Corner', visit: '3' };
    await renderScreen(<OrdersScreen />);
    expect(shown()).toEqual(['Dosa Corner']);
  });

  it('shows all months for an address that names none of them', async () => {
    navigation.params = { month: '1999-01' };
    await renderScreen(<OrdersScreen />);
    expect(shown()).toHaveLength(3);
  });

  it('sorts by cost, without months, and keeps only the large orders', async () => {
    await renderScreen(<OrdersScreen />);
    await press('Newest, change the order');
    await press('Most expensive', 'radio');
    expect(shown()).toEqual(['Biryani Blues', 'Royal Handi', 'Dosa Corner']);
    expect(screen.queryByRole('header', { name: 'December 2026' })).toBeNull();
    // Nothing to choose from: no second city, no discount.
    expect(screen.queryByRole('button', { name: /All cities|With a discount/ })).toBeNull();
    await press('Any amount, show only the large orders');
    await press('Show');
    expect(shown()).toEqual(['Biryani Blues']);
  });

  it('shows the orders over the amount somebody sets, until they want any again', async () => {
    await renderScreen(<OrdersScreen />);
    await press('Any amount, show only the large orders');
    const typed = () => screen.getByLabelText('Amount in rupees');
    expect(typed().props.value).toBe('500');
    await fireEvent.changeText(typed(), '20');
    expect(screen.getByText('At least ₹50')).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Show' })).toBeDisabled();
    await fireEvent.changeText(typed(), '20000');
    expect(screen.getByText('From ₹50 to ₹10,000.')).toBeOnTheScreen();
    await fireEvent.changeText(typed(), '450');
    expect(screen.getByText('2 of 3 orders cost more')).toBeOnTheScreen();
    await press('Show');
    expect(shown()).toEqual(['Royal Handi', 'Biryani Blues']);
    await press('Over ₹450, show only the large orders');
    expect(typed().props.value).toBe('450');
    await press('Any amount');
    expect(shown()).toHaveLength(3);
  });

  describe('with cities and discounts', () => {
    beforeEach(() => {
      reads.orders.mockResolvedValue([
        { ...row('a', 'Royal Handi', '2026-12-20', 48600, 'Biryani'), merchant_city: 'Jaipur' },
        {
          ...row('b', 'Dosa Corner', '2026-12-10', 20000, 'Dosa'),
          merchant_city: 'Udaipur',
          discount_total: -4000,
        },
        { ...row('c', 'Biryani Blues', '2026-11-05', 90000, 'Kebab'), merchant_city: 'Jaipur' },
      ]);
    });
    const names = () => screen.getAllByRole('button', { name: /₹.*(fees|saved)$/ });

    it('shows one city, with what went there', async () => {
      await renderScreen(<OrdersScreen />);
      await press('All cities, pick a city');
      await press('Jaipur, ₹1,386', 'radio');
      expect(names()).toHaveLength(2);
      expect(screen.getByText('in Jaipur')).toBeOnTheScreen();
      await press('Jaipur, pick a city');
      await press('All cities, ₹1,586', 'radio');
      expect(names()).toHaveLength(3);
    });

    it('shows the orders with a discount, and what it saved', async () => {
      await renderScreen(<OrdersScreen />);
      await press('With a discount');
      expect(names()).toHaveLength(1);
      expect(
        screen.getByRole('button', { name: 'Dosa Corner, 10 Dec · Dosa, ₹200, ₹40 saved' }),
      ).toBeOnTheScreen();
      expect(screen.getAllByText('₹40 saved')).toHaveLength(2);
    });

    it('opens on the city or the discounts in its address, and leaves them again', async () => {
      navigation.params = { month: 'all', city: 'Udaipur', discount: '1', visit: '4' };
      await renderScreen(<OrdersScreen />);
      expect(names()).toHaveLength(1);
      await search('sushi');
      await press('Show all orders');
      expect(names()).toHaveLength(3);
    });

    it('shows every order for an address with a city nobody ordered from', async () => {
      navigation.params = { city: 'Atlantis' };
      await renderScreen(<OrdersScreen />);
      expect(names()).toHaveLength(3);
    });
  });

  it('narrows down to one app once there are two', async () => {
    await renderScreen(<OrdersScreen />);
    expect(screen.queryByRole('button', { name: /pick an app/ })).toBeNull();
    await leaveScreen();
    reads.orders.mockResolvedValue([
      {
        ...row('a', 'Royal Handi', '2026-12-20', 48600, 'Biryani'),
        platform: 'swiggy',
        brand: 'toing',
      },
      row('b', 'Dosa Corner', '2026-12-10', 20000, 'Dosa'),
    ]);
    await renderScreen(<OrdersScreen />);
    await press('All apps, pick an app');
    await press('Toing, ₹486', 'radio');
    expect(shown()).toEqual(['Royal Handi']);
    expect(screen.getByText('from Toing')).toBeOnTheScreen();
    await search('sushi');
    await press('Show all orders');
    expect(shown()).toHaveLength(2);
  });

  it('says of an order with only fee bills that its food bill is missing', async () => {
    reads.orders.mockResolvedValue([
      listRow({ merchant_name: null, first_item: null, completeness: 'fees_only' }),
    ]);
    await renderScreen(<OrdersScreen />);
    expect(
      screen.getByRole('button', { name: 'Unknown place, 18 Dec, ₹486, Food bill missing' }),
    ).toBeOnTheScreen();
  });

  describe('with PDFs and bills to check', () => {
    beforeEach(() => {
      const kept = '2026-12-25T06:30:00.000Z';
      reads.orders.mockResolvedValue([
        {
          ...row('a', 'Royal Handi', '2026-12-20', 48600, 'Biryani'),
          source_invoices: [invoice({ held_until: kept })],
        },
        {
          ...row('b', 'Dosa Corner', '2026-12-10', 20000, 'Dosa'),
          source_invoices: [invoice({ held_until: kept, pinned_for_feedback: true })],
        },
        {
          ...row('c', 'Biryani Blues', '2026-11-05', 90000, 'Kebab'),
          source_invoices: [invoice({ held_until: null, status: 'needs_review' })],
        },
      ]);
    });
    const names = () => screen.getAllByRole('button', { name: /, ₹\d/ });

    it('shows the orders whose PDF is still here, and for how long', async () => {
      await renderScreen(<OrdersScreen />);
      await press('PDF kept');
      expect(names().map(({ props }) => props.accessibilityLabel)).toEqual([
        'Royal Handi, 20 Dec · Biryani, ₹486, 2 days left',
        'Dosa Corner, 10 Dec · Dosa, ₹200, Kept for your report',
      ]);
      await press('PDF kept');
      expect(names()).toHaveLength(3);
    });

    it('shows the bills to check, and opens on the PDFs from Account', async () => {
      navigation.params = { month: 'all', pdf: '1', visit: '5' };
      await renderScreen(<OrdersScreen />);
      expect(names()).toHaveLength(2);
      await press('To check');
      expect(screen.getByText('Nothing found')).toBeOnTheScreen();
      await press('Show all orders');
      await press('To check');
      expect(names()).toHaveLength(1);
    });

    it('offers neither where there is nothing to find', async () => {
      navigation.params = { month: 'all', pdf: '1', visit: '6' };
      reads.orders.mockResolvedValue([
        { ...row('a', 'Royal Handi', '2026-12-20', 48600, 'Biryani'), source_invoices: [] },
      ]);
      await renderScreen(<OrdersScreen />);
      expect(names()).toHaveLength(1);
      expect(screen.queryByRole('button', { name: /^(PDF kept|To check)$/ })).toBeNull();
    });
  });

  it('says when nothing fits, and shows everything again', async () => {
    await renderScreen(<OrdersScreen />);
    await search('sushi');
    expect(screen.getByText('Nothing found')).toBeOnTheScreen();
    await press('Show all orders');
    expect(shown()).toHaveLength(3);
  });

  it('says that dishes are not searched when they could not be read', async () => {
    reads.dishItems.mockRejectedValue(new ApiError('unexpected', 400));
    await renderScreen(<OrdersScreen />);
    await search('royal');
    expect(shown()).toEqual(['Royal Handi']);
    expect(screen.getByText(/only restaurants are searched/)).toBeOnTheScreen();
  });

  it('draws only some of hundreds of orders, and reads again when pulled', async () => {
    reads.orders.mockResolvedValue(
      Array.from({ length: 400 }, (_, index) => listRow({ id: `order-${index}` })),
    );
    await renderScreen(<OrdersScreen />);
    const rows = screen.getAllByRole('button', { name: /^Dum Pukht House/ });
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.length).toBeLessThan(60);
    const list = screen.getByTestId('orders-list');
    expect(list.props.showsVerticalScrollIndicator).toBe(false);
    await act(async () => list.props.refreshControl.props.onRefresh());
    await settle();
    expect(reads.orders).toHaveBeenCalledTimes(2);
  });

  it('puts the menu away while the keyboard is up', async () => {
    const heard: [event: string, listener: () => void][] = [];
    const tell = (event: string) =>
      act(async () => heard.forEach(([name, listener]) => name === event && listener()));
    jest.spyOn(Keyboard, 'addListener').mockImplementation((event, listener) => {
      heard.push([event, listener as () => void]);
      return { remove: jest.fn() } as unknown as EmitterSubscription;
    });
    await renderScreen(<OrdersScreen />);
    await tell('keyboardDidShow');
    expect(screen.queryByTestId('tab-bar')).toBeNull();
    await tell('keyboardDidHide');
    expect(screen.getByTestId('tab-bar')).toBeOnTheScreen();
  });
});
