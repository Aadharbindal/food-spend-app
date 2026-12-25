import { useNavigation } from 'expo-router';
import { FileText } from 'lucide-react-native';
import { View } from 'react-native';

import { ApiError, describeError } from '@/lib/errors';
import { NoPdfViewer } from '@/lib/pdfCache';
import { ActionRow } from '@/ui/ActionRow';
import { ProblemText } from '@/ui/primitives/ProblemText';

import { dateOf, daysLeft, daysLeftText } from './orderText';
import type { InvoiceState } from './queries';
import { useOriginalPdf } from './useOriginalPdf';

/** Opens the source invoice's PDF, and says how long it is still kept. */
export function OriginalPdfRow({ invoice, asOf }: { invoice: InvoiceState; asOf: Date }) {
  const navigation = useNavigation();
  const { open, opening, opened, error } = useOriginalPdf(invoice.id, () => navigation.isFocused());
  return (
    <View>
      <ActionRow
        icon={FileText}
        label="Original PDF"
        notes={opening ? ['Opening…'] : keptNotes(invoice, asOf, opened)}
        disabled={invoice.held_until === null}
        busy={opening}
        onPress={open}
      />
      {error !== null && <ProblemText>{whyNotOpened(error)}</ProblemText>}
    </View>
  );
}

/**
 * A PDF kept for a report has no countdown: it goes once the report is answered. The latest date
 * it can be kept shows after it has been opened (spec 7.8).
 */
function keptNotes(invoice: InvoiceState, asOf: Date, opened: boolean): string[] {
  const until = invoice.held_until;
  if (until === null) return ['No longer kept'];
  if (!invoice.pinned_for_feedback) return [daysLeftText(daysLeft(until, asOf))];
  return opened
    ? ['Kept for your report', `Kept until ${dateOf(until)}`]
    : ['Kept for your report'];
}

function whyNotOpened(error: unknown): string {
  if (error instanceof NoPdfViewer) {
    return 'No app on this phone opens PDFs. Install one from Google Play and try again.';
  }
  if (error instanceof ApiError && error.code === 'not_found') return 'This PDF is no longer kept.';
  return describeError(error);
}
