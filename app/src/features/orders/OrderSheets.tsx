import { useNavigation } from 'expo-router';

import { leave } from '@/lib/leave';
import { Sheet } from '@/ui/primitives/Sheet';
import { useLastShown } from '@/ui/useLastShown';

import { CorrectionForm } from './CorrectionForm';
import { DeleteForm } from './DeleteForm';
import { useCorrectOrder, useDeleteInvoice, useDeleteOrder, useReportProblem } from './mutations';
import type { OrderDetail } from './queries';
import { ReportForm } from './ReportForm';
import { sourceInvoicesOf } from './sourceInvoicesOf';

export type OpenSheet =
  { kind: 'correct' | 'report' | 'deleteOrder' } | { kind: 'deleteCopy'; invoiceId: string };

export type OrderSheetsProps = {
  detail: OrderDetail;
  open: OpenSheet | null;
  onClose: () => void;
  /** The change went through; `message` says what happened. */
  onDone: (message: string) => void;
};

/** The one bottom sheet of the page, with the form for what was chosen. */
export function OrderSheets({ detail, open, onClose, onDone }: OrderSheetsProps) {
  const navigation = useNavigation();
  const orderId = detail.order.id;
  const correct = useCorrectOrder(orderId);
  const report = useReportProblem(orderId);
  const deleteOrder = useDeleteOrder(orderId);
  const deleteCopy = useDeleteInvoice(orderId);
  const writes = [correct, report, deleteOrder, deleteCopy];
  const sources = sourceInvoicesOf(detail);

  // The form stays drawn while the sheet slides away.
  const shown = useLastShown(open);

  const close = () => {
    // What is being sent cannot be taken back, and its answer shows here.
    if (writes.some(({ busy }) => busy)) return;
    writes.forEach(({ reset }) => reset());
    onClose();
  };

  return (
    <Sheet open={open !== null} onClose={close}>
      {shown?.kind === 'correct' && (
        <CorrectionForm
          detail={detail}
          write={correct}
          onSaved={() => onDone('Saved. Your value replaces the one we read.')}
        />
      )}
      {shown?.kind === 'report' && sources.length > 0 && (
        <ReportForm
          invoices={sources}
          write={report}
          onSent={() => onDone('Report sent. We’ll check it.')}
        />
      )}
      {shown?.kind === 'deleteOrder' && (
        <DeleteForm
          title="Delete this order?"
          body="Its bill and every PDF of it are deleted for good. This can’t be undone."
          label="Delete order"
          write={deleteOrder}
          onKeep={close}
          onConfirm={() =>
            deleteOrder.run(undefined, () => {
              // The user may have gone back meanwhile: do not take another screen away.
              if (navigation.isFocused()) leave();
            })
          }
        />
      )}
      {shown?.kind === 'deleteCopy' && (
        <DeleteForm
          title="Delete this copy?"
          body="This copy and its PDF are deleted for good. The order stays."
          label="Delete copy"
          write={deleteCopy}
          onKeep={close}
          onConfirm={() => deleteCopy.run(shown.invoiceId, () => onDone('Copy deleted.'))}
        />
      )}
    </Sheet>
  );
}
