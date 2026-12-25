import { sourceInvoice, type InvoiceState, type OrderDetail } from './queries';

/** The invoice an open order's lines come from. */
export function sourceInvoiceOf({ items, charges, invoices }: OrderDetail): InvoiceState | null {
  return sourceInvoice({ order_items: items, order_charges: charges }, invoices);
}
