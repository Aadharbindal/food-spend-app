/** What the API says about the user's address for order emails. */
import { z } from 'zod';

import { apiFetch } from '@/lib/api';
import type { InboundAddress } from '@/lib/inboundAddress';
import type { components } from '@/types/api';

const PATH = '/v1/inbound-address';
type Schemas = components['schemas'];

/** Opened in the browser, so only what really leads to Gmail. */
const gmailLink = z.string().regex(/^https:\/\/mail(-settings)?\.google\.com\/mail\//);

const addressState: z.ZodType<Schemas['InboundAddressOut']> = z.object({
  available: z.boolean(),
  created_at: z.string().nullable(),
  last_order_at: z.string().nullable(),
  confirm_url: gmailLink.nullable(),
});
const newAddress: z.ZodType<Schemas['NewInboundAddressOut']> = z.object({
  address: z.string(),
  created_at: z.string(),
});

export type AddressState = Schemas['InboundAddressOut'];

export const fetchAddressState = (): Promise<AddressState> =>
  apiFetch(PATH, { schema: addressState });

export async function makeAddress(): Promise<InboundAddress> {
  const made = await apiFetch(PATH, { schema: newAddress, method: 'POST' });
  return { address: made.address, madeAt: made.created_at };
}

export const removeAddress = (): Promise<unknown> =>
  apiFetch(PATH, { schema: z.unknown(), method: 'DELETE' });
