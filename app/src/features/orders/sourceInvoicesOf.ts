import { sourceInvoices, type InvoiceState, type OrderDetail } from './queries';

/** The invoices an open order's lines come from: one for each bill of it, the food's first. */
export function sourceInvoicesOf({ items, charges, invoices }: OrderDetail): InvoiceState[] {
  return sourceInvoices({ order_items: items, order_charges: charges }, invoices);
}
