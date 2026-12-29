/** "Export my data": everything the account holds, as one file for the share menu. */
import { apiDownload } from '@/lib/api';
import { downloadTo } from '@/lib/download';
import { shareFile } from '@/lib/sharedFile';

export const exportMyData = (): Promise<void> =>
  shareFile({
    name: 'spendish-data.json',
    mimeType: 'application/json',
    title: 'Export my data',
    // Few exports are allowed a day, so one that is here waits for the user to come back.
    write: async (file, signal) => {
      await apiDownload('/v1/me/export', downloadTo(file.uri), signal);
    },
  });
