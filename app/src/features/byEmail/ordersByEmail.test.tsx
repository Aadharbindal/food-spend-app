/** @jest-environment ./jest.skia-env.js */
import { fireEvent, screen } from '@testing-library/react-native';
import { Linking, Share } from 'react-native';

import { secureItems } from '@/features/auth/testing/fakeSecureStore';
import {
  leaveScreen,
  press,
  renderScreen,
  resetScreen,
} from '@/features/orders/testing/renderScreen';
import { apiFetch } from '@/lib/api';
import { ApiError } from '@/lib/errors';
import { readInboundAddress, saveInboundAddress } from '@/lib/inboundAddress';

import { fetchAddressState, type AddressState } from './inboundAddressApi';
import { OrdersByEmailScreen } from './OrdersByEmailScreen';
import { GMAIL_SEARCH } from './setUpText';

jest.mock('@shopify/react-native-skia', () =>
  jest.requireActual<{ skiaMock: () => unknown }>('@/ui/testing/skiaMock').skiaMock(),
);
jest.mock('@/lib/supabase', () => ({
  supabase: {},
  storedAccount: () => Promise.resolve({ id: 'user-a', email: null }),
}));
// A closed sheet is gone at once.
jest.mock('@/ui/motion/useMotionPolicy', () => ({
  useMotionPolicy: () => ({ reduced: true, lowRam: true, gyro: false }),
}));
jest.mock('@/lib/api', () => ({ apiFetch: jest.fn() }));
jest.mock(
  'expo-secure-store',
  () =>
    jest.requireActual<typeof import('@/features/auth/testing/fakeSecureStore')>(
      '@/features/auth/testing/fakeSecureStore',
    ).secureStoreModule,
);
jest.mock('expo-router', () =>
  jest
    .requireActual<typeof import('@/features/orders/testing/renderScreen')>(
      '@/features/orders/testing/renderScreen',
    )
    .routerModule(),
);

const MADE_AT = '2027-01-02T10:00:00Z';
const ADDRESS = 'made.up+word@mail.example';
const LINK = 'https://mail-settings.google.com/mail/vf-made-up';
const NONE: AddressState = {
  available: true,
  created_at: null,
  last_order_at: null,
  confirm_url: null,
};
const MADE: AddressState = { ...NONE, created_at: MADE_AT };

/** What the server knows; the calls below change it as the real one does. */
let state: AddressState;
let failing: ApiError | null;
const calls: string[] = [];

beforeEach(() => {
  secureItems.clear();
  resetScreen();
  state = NONE;
  failing = null;
  calls.length = 0;
  jest.mocked(apiFetch).mockImplementation((_path, { schema, method = 'GET' }) => {
    calls.push(method);
    if (failing !== null) return Promise.reject(failing);
    if (method === 'POST') {
      state = MADE;
      return Promise.resolve(schema.parse({ address: ADDRESS, created_at: MADE_AT }));
    }
    if (method === 'DELETE') state = NONE;
    return Promise.resolve(schema.parse(method === 'DELETE' ? undefined : state));
  });
});
afterEach(async () => {
  await leaveScreen();
  jest.restoreAllMocks();
});

const show = () => renderScreen(<OrdersByEmailScreen />);

it('makes an address, shows what to do with it, and knows it the next time', async () => {
  await show();
  expect(screen.queryByText(GMAIL_SEARCH)).toBeNull();
  await press('Make my address');
  expect(screen.getByText(ADDRESS)).toBeOnTheScreen();
  expect(screen.getByText(GMAIL_SEARCH)).toBeOnTheScreen();
  expect(screen.getByText(/^Waiting for Gmail/)).toBeOnTheScreen();
  await leaveScreen();
  await show();
  expect(screen.getByText(ADDRESS)).toBeOnTheScreen();
});

it('still shows the address when the phone cannot keep it', async () => {
  jest.spyOn(secureItems, 'set').mockImplementationOnce(() => {
    throw new Error('full');
  });
  await show();
  await press('Make my address');
  expect(screen.getByText(ADDRESS)).toBeOnTheScreen();
});

it('sends the steps, the address and the search to a computer', async () => {
  const share = jest.spyOn(Share, 'share').mockResolvedValue({
    action: 'sharedAction',
    activityType: undefined,
  });
  state = MADE;
  await saveInboundAddress('user-a', { address: ADDRESS, madeAt: MADE_AT });
  await show();
  await press('Send these steps to my computer');
  const { message } = share.mock.calls[0]![0] as { message: string };
  expect(message).toContain(ADDRESS);
  expect(message).toContain(GMAIL_SEARCH);
});

it('opens Gmail’s link once it has come', async () => {
  const open = jest.spyOn(Linking, 'openURL').mockRejectedValueOnce(new Error('no browser'));
  state = { ...MADE, confirm_url: LINK };
  await saveInboundAddress('user-a', { address: ADDRESS, madeAt: MADE_AT });
  await show();
  await press('Confirm in Gmail');
  expect(open).toHaveBeenCalledWith(LINK);
  expect(screen.getByText(/didn’t open/)).toBeOnTheScreen();
});

it('never takes a link that leads elsewhere', () => {
  state = { ...MADE, confirm_url: 'https://mail.google.com.example.com/mail/vf-x' };
  expect(() => fetchAddressState()).toThrow('must match pattern');
});

it('says that it works once an order came', async () => {
  state = { ...MADE, last_order_at: '2027-01-03T10:00:00Z' };
  await saveInboundAddress('user-a', { address: ADDRESS, madeAt: MADE_AT });
  await show();
  expect(screen.getByText(/^It works. The last order email came on 3 Jan/)).toBeOnTheScreen();
  expect(screen.queryByText(ADDRESS)).toBeNull();
});

it('does not show an address that was replaced on another phone', async () => {
  state = { ...MADE, created_at: '2027-01-05T10:00:00Z' };
  await saveInboundAddress('user-a', { address: ADDRESS, madeAt: MADE_AT });
  await show();
  expect(screen.queryByText(ADDRESS)).toBeNull();
  expect(screen.getByText(/only be shown on the phone it was made on/)).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: /^Make a new address/ }));
  await press('Make a new one');
  expect(screen.getByText(ADDRESS)).toBeOnTheScreen();
});

it('stops only after asking, and says when that failed', async () => {
  state = MADE;
  await saveInboundAddress('user-a', { address: ADDRESS, madeAt: MADE_AT });
  await show();
  await press('Stop orders by email');
  expect(calls).not.toContain('DELETE');
  failing = new ApiError('network', 0);
  await press('Stop');
  expect(screen.getByText(/^Can’t reach Spendish/)).toBeOnTheScreen();
  failing = null;
  await press('Stop');
  expect(screen.getByRole('button', { name: 'Make my address' })).toBeOnTheScreen();
  expect(await readInboundAddress('user-a')).toBeUndefined();
});

it('says why no address could be made', async () => {
  await show();
  failing = new ApiError('rate_limited', 429);
  await press('Make my address');
  expect(screen.getByText(/^Too many requests/)).toBeOnTheScreen();
});

it('offers another try when it cannot be read', async () => {
  failing = new ApiError('network', 0);
  await show();
  expect(screen.getByText('Couldn’t load orders by email')).toBeOnTheScreen();
});

it('points to PDFs where it is not available', async () => {
  state = { ...NONE, available: false };
  await show();
  expect(screen.getByText(/Add your invoices as PDFs/)).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Make my address' })).toBeNull();
});
