import { fetchOrders, fetchSheetCharges, fetchSheetItems } from '@/features/orders/queries';
import { shareFile } from '@/lib/sharedFile';

import { ordersSheet } from './spreadsheet';

/** "Orders for Excel": every order, read anew, as one file for the share menu. */
export const shareOrdersFile = (): Promise<void> =>
  shareFile({
    name: 'spendish-orders.csv',
    mimeType: 'text/csv',
    title: 'Orders for Excel',
    write: async (file) => {
      const [orders, items, charges] = await Promise.all([
        fetchOrders(new Date()),
        fetchSheetItems(),
        fetchSheetCharges(),
      ]);
      file.writeSync(ordersSheet(orders, items, charges));
    },
  });
