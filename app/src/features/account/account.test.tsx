/** @jest-environment ./jest.skia-env.js */
import { act, fireEvent, screen } from '@testing-library/react-native';
import { authenticateAsync, getEnrolledLevelAsync } from 'expo-local-authentication';
import { requestPermissionsAsync } from 'expo-notifications';
import { setItemAsync } from 'expo-secure-store';
import { Linking, StyleSheet } from 'react-native';

import { fetchAddressState, type AddressState } from '@/features/byEmail/inboundAddressApi';
import { invoice, listRow } from '@/features/orders/testing/orderRows';
import {
  leaveScreen,
  navigation,
  press,
  profile,
  reads,
  renderScreen,
  resetScreen,
  settle,
} from '@/features/orders/testing/renderScreen';
import { amountsHidden } from '@/lib/amountsHidden';
import { ApiError } from '@/lib/errors';
import { forgetSettings, readSettings } from '@/lib/phoneSettings';
import { sampleMode } from '@/lib/sampleMode';
import type { ItemRow } from '@/lib/summary';
import { tokens } from '@/ui/tokens';

import { AccountScreen } from './AccountScreen';
import { NameScreen } from './NameScreen';
import { shareOrdersFile } from './ordersFile';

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
const ID = 'user-a';
jest.mock('@/lib/supabase', () => ({
  supabase: {},
  storedAccount: () =>
    Promise.resolve({
      id: 'user-a',
      email: 'asha@example.com',
      provider: 'google',
      createdAt: Date.parse('2026-11-05T06:30:00Z'),
      hasPassword: false,
    }),
}));
jest.mock('expo-secure-store', () => {
  const { secureStoreModule } = jest.requireActual<
    typeof import('@/features/auth/testing/fakeSecureStore')
  >('@/features/auth/testing/fakeSecureStore');
  return { ...secureStoreModule, setItemAsync: jest.fn(secureStoreModule.setItemAsync) };
});
jest.mock('expo-notifications', () => ({
  AndroidImportance: { DEFAULT: 5 },
  setNotificationChannelAsync: () => Promise.resolve(null),
  getPermissionsAsync: () => Promise.resolve({ granted: true }),
  requestPermissionsAsync: jest.fn(() => Promise.resolve({ granted: true })),
}));
jest.mock('expo-local-authentication', () => ({
  SecurityLevel: { NONE: 0 },
  getEnrolledLevelAsync: jest.fn(() => Promise.resolve(1)),
  authenticateAsync: jest.fn(() => Promise.resolve({ success: true })),
}));
jest.mock('@/features/byEmail/inboundAddressApi', () => ({ fetchAddressState: jest.fn() }));
jest.mock('./ordersFile', () => ({ shareOrdersFile: jest.fn(() => Promise.resolve()) }));
jest.mock('@/lib/sharedFile', () => ({ cancelSharing: jest.fn() }));
const shareOrders = jest.mocked(shareOrdersFile);
const unlock = jest.mocked(authenticateAsync);
const addressState = jest.mocked(fetchAddressState);
const BY_EMAIL: AddressState = {
  available: true,
  created_at: null,
  last_order_at: null,
  confirm_url: null,
};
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

beforeEach(async () => {
  resetScreen();
  reads.dishItems.mockResolvedValue([]);
  shareOrders.mockClear();
  addressState.mockResolvedValue({ ...BY_EMAIL, available: false });
  amountsHidden.set(false);
  await forgetSettings();
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

const switchOf = (name: RegExp) => screen.getByRole('switch', { name });
const isOn = (name: RegExp) => switchOf(name).props.accessibilityState.checked as boolean;
const flip = async (name: RegExp) => {
  await fireEvent.press(switchOf(name));
  await settle();
};
const row = (name: RegExp) => screen.getByRole('button', { name });
const isDisabled = (name: RegExp) => row(name).props.accessibilityState.disabled as boolean;

const NOW = Date.parse('2026-12-23T06:30:00Z');
const held = (until: string | null) => ({
  ...invoice(),
  held_until: until,
});
const ORDERS = [
  listRow({
    id: 'a',
    grand_total: 48600,
    ordered_at: '2026-12-10T15:42:00+00:00',
    source_invoices: [held('2027-01-20T00:00:00Z')],
  }),
  listRow({
    id: 'b',
    merchant_name: 'Royal Handi',
    grand_total: 20040,
    ordered_at: '2026-12-02T15:42:00+00:00',
    source_invoices: [held(null)],
  }),
  listRow({
    id: 'c',
    merchant_name: null,
    ordered_at: '2026-07-10T15:42:00+00:00',
    grand_total: 0,
    source_invoices: [held(null)],
  }),
];

const BIRYANI: ItemRow = {
  order_id: 'a',
  raw_name: 'Chicken Biryani',
  variant_raw: null,
  line_kind: 'item',
  unit_price: 48600,
  line_total: 48600,
};

describe('Account', () => {
  beforeEach(() => {
    jest.spyOn(Date, 'now').mockReturnValue(NOW);
    reads.orders.mockResolvedValue(ORDERS);
    reads.dishItems.mockResolvedValue([BIRYANI]);
  });

  it('is a card with the name, and with everything so far on its back', async () => {
    await renderScreen(<AccountScreen />);
    await press('Asha. With Spendish since November 2026');
    expect(
      row(/^₹686 on food since July 2026, 3 orders, 2 restaurants, 1 dish$/),
    ).toBeOnTheScreen();
    await press(/^₹686 on food/);
    expect(row(/^Asha\. With/)).toBeOnTheScreen();
  });

  it('says how they sign in, and leads to Settings and the guide', async () => {
    await renderScreen(<AccountScreen />);
    expect(screen.getByText('asha@example.com')).toBeOnTheScreen();
    expect(screen.getByText('Signed in with Google')).toBeOnTheScreen();
    await press('Settings');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/settings');
    await press('How to get invoices');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/guide');
  });

  it('never shows a zero for what it could not read', async () => {
    reads.orders.mockRejectedValue(new ApiError('network', 0));
    await renderScreen(<AccountScreen />);
    await press(/^Asha\./);
    expect(row(/^– on food$/)).toBeOnTheScreen();
    expect(screen.queryByText('0')).toBeNull();
    expect(screen.queryByText('₹0')).toBeNull();
    expect(screen.queryByText(/on a plate/)).toBeNull();
  });

  it('opens Orders on those whose PDF is still here', async () => {
    await renderScreen(<AccountScreen />);
    await press('Invoice PDFs, 1 PDF still here to open');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith({
      pathname: '/orders',
      params: { month: 'all', pdf: '1', visit: String(NOW) },
    });
  });

  it('offers the picture of the newest month with orders', async () => {
    await renderScreen(<AccountScreen />);
    await press('December on a plate. A picture to send to friends');
    expect(navigation.router.navigate).toHaveBeenLastCalledWith('/share-month');
  });

  it('shows the whole plate on that offer, with the same space on three sides', async () => {
    await renderScreen(<AccountScreen />);
    const { height, plate } = tokens.size.offer;
    // Without a size of its own an image has that of its file, far larger than the card.
    const drawn = StyleSheet.flatten(screen.getByTestId('offer-plate').props.style);
    expect(drawn).toMatchObject({ width: plate, height: plate });
    expect(plate).toBeLessThan(height);
  });

  it('offers nothing it has no orders for', async () => {
    reads.orders.mockResolvedValue([]);
    await renderScreen(<AccountScreen />);
    expect(isDisabled(/^Invoice PDFs/)).toBe(true);
    expect(isDisabled(/^Orders for Excel/)).toBe(true);
    expect(screen.queryByText(/on a plate/)).toBeNull();
  });

  it('leaves the sample orders out of what is shared', async () => {
    await act(async () => sampleMode.start());
    await renderScreen(<AccountScreen />);
    expect(isDisabled(/^Invoice PDFs, Not for the sample orders$/)).toBe(true);
    expect(isDisabled(/^Orders for Excel, Not for the sample orders$/)).toBe(true);
    expect(screen.queryByText(/on a plate/)).toBeNull();
    await press(/^Asha\./);
    expect(row(/on the sample orders/)).toBeOnTheScreen();
    await act(async () => sampleMode.end());
  });

  it('makes the file for Excel once, and says when there is none', async () => {
    let fail = (_: Error) => undefined as void;
    shareOrders.mockReturnValueOnce(new Promise((_, reject) => (fail = reject)));
    await renderScreen(<AccountScreen />);
    await press(/^Orders for Excel/);
    expect(row(/^Orders for Excel, Preparing the file…$/).props.accessibilityState.busy).toBe(true);
    await press(/^Orders for Excel/);
    expect(shareOrders).toHaveBeenCalledTimes(1);
    await act(async () => fail(new ApiError('network', 0)));
    expect(screen.getByRole('alert')).toBeOnTheScreen();
    await press(/^Orders for Excel/);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('writes to us, or says the address when the phone has no email app', async () => {
    const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    await renderScreen(<AccountScreen />);
    await press(/^Write to us/);
    expect(open).toHaveBeenCalledWith(expect.stringMatching(/^mailto:/));
    open.mockRejectedValue(new Error('no app'));
    await press(/^Write to us/);
    expect(screen.getByText(/No email app opened\. Write to .+@/)).toBeOnTheScreen();
  });

  it('changes the name, and takes it away when it is left empty', async () => {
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
    await renderScreen(<AccountScreen />);
    expect(row(/^Your account\./)).toBeOnTheScreen();
    expect(screen.getByRole('button', { name: 'Add your name' })).toBeOnTheScreen();
  });
});

describe('this phone', () => {
  beforeEach(() => reads.orders.mockResolvedValue(ORDERS));

  it('hides every amount, keeps that, and shows them again', async () => {
    await renderScreen(<AccountScreen />);
    await flip(/^Hide amounts/);
    expect(isOn(/^Hide amounts/)).toBe(true);
    await press(/^Asha\./);
    expect(row(/^₹•••• on food/)).toBeOnTheScreen();
    expect((await readSettings(ID)).amountsHidden).toBe(true);
    await flip(/^Hide amounts/);
    expect(row(/^₹686 on food/)).toBeOnTheScreen();
  });

  it('turns the lock on and off only after the phone’s own check', async () => {
    unlock.mockResolvedValueOnce({ success: false, error: 'user_cancel' });
    await renderScreen(<AccountScreen />);
    await flip(/^App lock/);
    expect(isOn(/^App lock/)).toBe(false);
    await flip(/^App lock/);
    expect(isOn(/^App lock/)).toBe(true);
    expect((await readSettings(ID)).locked).toBe(true);
    unlock.mockResolvedValueOnce({ success: false, error: 'user_cancel' });
    await flip(/^App lock/);
    expect(isOn(/^App lock/)).toBe(true);
    await flip(/^App lock/);
    expect(isOn(/^App lock/)).toBe(false);
  });

  it('says that a lock needs one on the phone', async () => {
    jest.mocked(getEnrolledLevelAsync).mockResolvedValueOnce(0);
    await renderScreen(<AccountScreen />);
    await flip(/^App lock/);
    expect(isOn(/^App lock/)).toBe(false);
    expect(screen.getByText(/^This phone has no screen lock/)).toBeOnTheScreen();
  });

  it('says so when the phone cannot keep a setting', async () => {
    await renderScreen(<AccountScreen />);
    jest.mocked(setItemAsync).mockRejectedValueOnce(new Error('full'));
    await flip(/^Hide amounts/);
    expect(isOn(/^Hide amounts/)).toBe(false);
    expect(screen.getByText(/couldn’t be saved on this phone/)).toBeOnTheScreen();
  });

  it('sets the weekly reminder, changes it and turns it off', async () => {
    await renderScreen(<AccountScreen />);
    await press('Your week, Off');
    await press('Wednesday', 'radio');
    await flip(/^Show amounts/);
    await press('Save');
    expect((await readSettings(ID)).reminderAmounts).toBe(true);
    await press('Your week, Wednesday at 7 PM');
    expect(screen.getByRole('radio', { name: 'Wednesday' })).toBeChecked();
    await press('Turn off');
    expect(row(/^Your week, Off$/)).toBeOnTheScreen();
    expect((await readSettings(ID)).reminder).toBeNull();
  });

  it('says that Android blocks it, and leads to where that is changed', async () => {
    const settings = jest.spyOn(Linking, 'openSettings').mockResolvedValue();
    jest.mocked(requestPermissionsAsync).mockResolvedValueOnce({ granted: false } as never);
    await renderScreen(<AccountScreen />);
    await press('Your week, Off');
    await press('Save');
    expect(screen.getByText(/Android doesn’t let Spendish/)).toBeOnTheScreen();
    await press('Open the phone’s settings');
    expect(settings).toHaveBeenCalled();
    expect((await readSettings(ID)).reminder).toBeNull();
  });
});

describe('orders by email', () => {
  const MADE = { ...BY_EMAIL, created_at: '2027-01-02T10:00:00Z' };

  it.each([
    [BY_EMAIL, 'Orders by email, New Swiggy and Toing orders add themselves'],
    [MADE, 'Orders by email, Finish setting it up in Gmail'],
    [{ ...MADE, last_order_at: '2027-01-03T10:00:00Z' }, 'Orders by email, On'],
  ])('says how far it is', async (state, label) => {
    addressState.mockResolvedValue(state);
    await renderScreen(<AccountScreen />);
    await press(label);
    expect(navigation.router.navigate).toHaveBeenCalledWith('/by-email');
  });

  it('is not offered where the server has none', async () => {
    await renderScreen(<AccountScreen />);
    expect(screen.queryByRole('button', { name: /^Orders by email/ })).toBeNull();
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
