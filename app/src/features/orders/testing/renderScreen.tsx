/** Renders an order screen the way the app does: safe area, query client, fake reads. */
import { QueryClientProvider, useQuery, type QueryClient } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react-native';
import type { ReactElement } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import type { Profile } from '@/features/account/useProfile';
import { createQueryClient } from '@/lib/queryClient';
import type { ItemRow } from '@/lib/summary';

import type { FeeCharge, OrderDetail, OrderListRow } from '../queries';

const METRICS = {
  frame: { x: 0, y: 0, width: 360, height: 800 },
  insets: { top: 24, right: 0, bottom: 24, left: 0 },
};

/** What the database answers; a test sets each before it renders. */
export const reads = {
  orders: jest.fn<Promise<OrderListRow[]>, []>(),
  order: jest.fn<Promise<OrderDetail | null>, [id: string]>(),
  dishItems: jest.fn<Promise<ItemRow[]>, []>(),
  fees: jest.fn<Promise<FeeCharge[]>, []>(),
};

/** `../queries` with its reads answered by `reads`; the keys and all else are the real ones. */
export function queriesModule() {
  const actual = jest.requireActual<typeof import('../queries')>('../queries');
  return {
    ...actual,
    useOrders: () => useQuery({ queryKey: actual.ORDERS_QUERY_KEY, queryFn: () => reads.orders() }),
    useOrder: (id: string) =>
      useQuery({ queryKey: actual.orderQueryKey(id), queryFn: () => reads.order(id) }),
    useDishItems: () =>
      useQuery({ queryKey: actual.DISH_ITEMS_QUERY_KEY, queryFn: () => reads.dishItems() }),
    useFeeCharges: () =>
      useQuery({ queryKey: actual.FEE_CHARGES_QUERY_KEY, queryFn: () => reads.fees() }),
  };
}

/** Who the screens say is using the app. */
export const profile: Profile = {
  state: 'known',
  name: 'Asha',
  email: 'asha@example.com',
  initial: 'A',
  keepName: jest.fn(() => Promise.resolve()),
};

/** `@/features/account/useProfile` with that profile. */
export const profileModule = () => ({ useProfile: () => profile });

export const navigation = {
  router: {
    navigate: jest.fn(),
    back: jest.fn(),
    replace: jest.fn(),
    setParams: jest.fn(),
    canGoBack: jest.fn(() => true),
  },
  focused: true,
  params: {} as Record<string, string>,
};

export function routerModule() {
  return {
    router: navigation.router,
    useLocalSearchParams: () => navigation.params,
    useIsFocused: () => navigation.focused,
    useNavigation: () => ({ isFocused: () => navigation.focused }),
  };
}

/** Of every screen the test has rendered. */
const clients: QueryClient[] = [];

/** A query client that does not wait between tries; `seed` fills its cache first. */
export async function renderScreen(element: ReactElement, seed?: (client: QueryClient) => void) {
  const client = createQueryClient();
  clients.push(client);
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retryDelay: 0 } });
  seed?.(client);
  await render(
    <SafeAreaProvider initialMetrics={METRICS}>
      <QueryClientProvider client={client}>{element}</QueryClientProvider>
    </SafeAreaProvider>,
  );
  await settle();
}

/** Lets reads, their tries and the renders after them finish. */
export async function settle(): Promise<void> {
  await act(async () => {
    for (let turn = 0; turn < 10; turn += 1) await new Promise((next) => setTimeout(next, 0));
  });
}

export async function press(
  name: string | RegExp,
  role: 'button' | 'radio' | 'link' | 'tab' = 'button',
) {
  await fireEvent.press(screen.getByRole(role, { name }));
  await settle();
}

export function resetScreen(): void {
  Object.values(reads).forEach((read) => read.mockReset());
  Object.values(navigation.router).forEach((spy) => spy.mockClear());
  Object.assign(profile, { state: 'known', name: 'Asha', initial: 'A' });
  jest.mocked(profile.keepName).mockClear();
  navigation.focused = true;
  navigation.params = {};
}

/**
 * For `afterEach`. The screen goes first, so that nothing reads into an emptied client. A client
 * left with data would keep the Jest worker alive for the 5 minutes until it drops old data.
 */
export async function leaveScreen(): Promise<void> {
  await cleanup();
  clients.splice(0).forEach((client) => client.clear());
}
