import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { usePhoneValue } from '@/features/account/usePhoneValue';
import {
  forgetInboundAddress,
  readInboundAddress,
  saveInboundAddress,
  type InboundAddress,
} from '@/lib/inboundAddress';

import {
  fetchAddressState,
  makeAddress,
  removeAddress,
  type AddressState,
} from './inboundAddressApi';

const ADDRESS_STATE_KEY = ['inboundAddress', 'state'] as const;
/** How often to look for Gmail's link while the page waits for it. */
const LOOK_AGAIN_MS = 10_000;

/** How the address is doing. @param waiting the page is open and may be waiting for Gmail */
export function useAddressState(waiting = false) {
  return useQuery({
    queryKey: ADDRESS_STATE_KEY,
    queryFn: fetchAddressState,
    refetchInterval: ({ state: { data } }) =>
      waiting && data?.created_at != null && data.last_order_at === null ? LOOK_AGAIN_MS : false,
  });
}

/** The address as this phone knows it, and making and removing it. */
export function useAddress(state: { created_at: string | null } | undefined) {
  const queryClient = useQueryClient();
  const { value, write } = usePhoneValue<InboundAddress | null>(
    'inboundAddress',
    async (id) => (await readInboundAddress(id)) ?? null,
    null,
  );
  const nowMade = (created_at: string | null) =>
    queryClient.setQueryData<AddressState>(ADDRESS_STATE_KEY, {
      available: true,
      created_at,
      last_order_at: null,
      confirm_url: null,
    });
  // The answer may have been lost after the server did it.
  const onError = () => void queryClient.invalidateQueries({ queryKey: ADDRESS_STATE_KEY });
  const make = useMutation({
    mutationFn: async () => {
      const made = await makeAddress();
      await write((id) => keptIfPossible(made, () => saveInboundAddress(id, made)));
      nowMade(made.madeAt);
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: async () => {
      await removeAddress();
      await write(() => keptIfPossible(null, forgetInboundAddress));
      nowMade(null);
    },
    onError,
  });
  return {
    /** Undefined while it is read; null when this phone does not know the one in use. */
    address:
      value === undefined || state === undefined
        ? undefined
        : value !== null && value.madeAt === state.created_at
          ? value.address
          : null,
    make,
    remove,
  };
}

/** A phone that cannot keep the address still shows it, until the app is closed. */
async function keptIfPossible<Value>(value: Value, keep: () => Promise<void>): Promise<Value> {
  try {
    await keep();
  } catch {
    // Nothing the user could do about it now; on the next start a new one can be made.
  }
  return value;
}
