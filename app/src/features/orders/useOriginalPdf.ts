import { useEffect, useRef, useState } from 'react';

import { openOriginalPdf } from '@/lib/pdfCache';

/** Opening a PDF from a screen: once at a time, and only while the user is still there. */
export function useOriginalPdf(invoiceId: string, isFocused: () => boolean) {
  const [state, setState] = useState({ opening: false, opened: false, error: null as unknown });
  const running = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const open = () => {
    // A second tap can come before the row is drawn as busy.
    if (running.current) return;
    running.current = true;
    setState((before) => ({ ...before, opening: true, error: null }));
    openOriginalPdf(invoiceId, () => mounted.current && isFocused())
      .then(
        (opened) =>
          setState((before) => ({
            opening: false,
            opened: before.opened || opened,
            error: null,
          })),
        (error: unknown) => setState((before) => ({ ...before, opening: false, error })),
      )
      .finally(() => {
        running.current = false;
      });
  };
  return { ...state, open };
}
