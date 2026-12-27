/** @jest-environment ./jest.skia-env.js */
import { fireEvent, screen } from '@testing-library/react-native';

import { listRow } from '@/features/orders/testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  profile,
  reads,
  renderScreen,
  resetScreen,
} from '@/features/orders/testing/renderScreen';
import { ApiError } from '@/lib/errors';

import { AccountScreen } from './AccountScreen';
import { NameScreen } from './NameScreen';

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
jest.mock('@/features/orders/queries', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .queriesModule(),
);
jest.mock('./useProfile', () =>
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

beforeEach(resetScreen);
afterEach(leaveScreen);

describe('Account', () => {
  it('says whose it is and what is in it, and leads to Settings and the guide', async () => {
    reads.orders.mockResolvedValue([
      listRow({ id: 'a', grand_total: 48600 }),
      listRow({ id: 'b', merchant_name: 'Royal Handi', grand_total: 20040 }),
      listRow({
        id: 'c',
        merchant_name: null,
        ordered_at: '2026-07-10T15:42:00+00:00',
        grand_total: 0,
      }),
    ]);
    await renderScreen(<AccountScreen />);
    expect(screen.getByRole('header', { name: 'Asha' })).toBeOnTheScreen();
    expect(screen.getByText('asha@example.com')).toBeOnTheScreen();
    expect(screen.getByText('orders')).toBeOnTheScreen();
    expect(screen.getByText('₹686')).toBeOnTheScreen();
    expect(screen.getByText('since July')).toBeOnTheScreen();
    expect(screen.getByText('restaurants')).toBeOnTheScreen();
    await press('Settings');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/settings');
    await press('How to get invoices');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/guide');
  });

  it('never shows a zero for what it could not read', async () => {
    reads.orders.mockRejectedValue(new ApiError('network', 0));
    await renderScreen(<AccountScreen />);
    expect(screen.getAllByText('–')).toHaveLength(3);
    expect(screen.queryByText('0')).toBeNull();
  });

  it('changes the name, and takes it away when it is left empty', async () => {
    reads.orders.mockResolvedValue([]);
    await renderScreen(<AccountScreen />);
    await press('Edit name');
    const field = screen.getByLabelText('What should we call you?');
    expect(field.props.value).toBe('Asha');
    await fireEvent.changeText(field, '  Asha  Rao ');
    await press('Save');
    expect(profile.keepName).toHaveBeenLastCalledWith('Asha Rao');
    await press('Edit name');
    await fireEvent.changeText(screen.getByLabelText('What should we call you?'), ' ');
    await press('Save');
    expect(profile.keepName).toHaveBeenLastCalledWith(null);
  });

  it('asks for a name where there is none', async () => {
    profile.name = null;
    reads.orders.mockResolvedValue([listRow()]);
    await renderScreen(<AccountScreen />);
    expect(screen.getByRole('header', { name: 'Your account' })).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Add your name' })).toBeOnTheScreen();
  });
});

describe('the name step', () => {
  it('keeps the name typed, but not an empty one', async () => {
    await renderScreen(<NameScreen />);
    expect(screen.getByRole('button', { name: 'Continue' })).toBeDisabled();
    await fireEvent.changeText(screen.getByLabelText('Your name'), ' Asha ');
    await press('Continue');
    expect(profile.keepName).toHaveBeenCalledWith('Asha');
  });

  it('can be skipped', async () => {
    await renderScreen(<NameScreen />);
    await press('Skip for now');
    expect(profile.keepName).toHaveBeenCalledWith(null);
  });
});
