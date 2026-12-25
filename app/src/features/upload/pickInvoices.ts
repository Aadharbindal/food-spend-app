import { getDocumentAsync } from 'expo-document-picker';
import { useCallback, useRef, useState } from 'react';

import { enqueue } from '@/lib/uploadQueue';

/** Some apps save a PDF without saying that it is one, so its first bytes decide (queueFiles). */
const TYPES = ['application/pdf', 'application/octet-stream'];

/** Opens the system's file picker and adds what is chosen. Closing it changes nothing. */
async function pickInvoices(): Promise<void> {
  // Not into the picker's own cache: the queue makes the only copy.
  const picked = await getDocumentAsync({
    type: TYPES,
    multiple: true,
    copyToCacheDirectory: false,
  });
  if (!picked.canceled) await enqueue(picked.assets.map(({ uri, name }) => ({ uri, name })));
}

export type Picker = { pick: () => void; failed: boolean };

/** The picker behind a button: a second tap does not open it twice. */
export function usePicker(): Picker {
  const busy = useRef(false);
  const [failed, setFailed] = useState(false);
  const pick = useCallback(() => {
    if (busy.current) return;
    busy.current = true;
    setFailed(false);
    pickInvoices()
      .catch(() => setFailed(true))
      .finally(() => {
        busy.current = false;
      });
  }, []);
  return { pick, failed };
}
