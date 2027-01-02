/**
 * The address that brings the user's order emails to us. The server keeps only its hash, so this
 * phone is the one place that can show it again (phoneStore).
 */
import { z } from 'zod';

import { phoneStore } from './phoneStore';

const inboundAddressSchema = z.object({
  address: z.string().min(1),
  /** When the server made it: another date there means this one was replaced. */
  madeAt: z.string().min(1),
});

export type InboundAddress = z.infer<typeof inboundAddressSchema>;

export const {
  read: readInboundAddress,
  save: saveInboundAddress,
  forget: forgetInboundAddress,
} = phoneStore<InboundAddress>('spendish-inbound-address', 'inbound', inboundAddressSchema);
