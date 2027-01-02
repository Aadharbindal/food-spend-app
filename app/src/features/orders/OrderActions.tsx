import { Flag, PencilLine, Trash2 } from 'lucide-react-native';
import { StyleSheet, View } from 'react-native';

import { ActionRow } from '@/ui/ActionRow';
import { IconButton } from '@/ui/primitives/IconButton';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { editableLines } from './corrections';
import type { OpenSheet } from './OrderSheets';
import { billName, copyStatus, dateOf } from './orderText';
import { OriginalPdfRow } from './OriginalPdfRow';
import type { InvoiceState, OrderDetail } from './queries';
import { sourceInvoicesOf } from './sourceInvoicesOf';

export type OrderActionsProps = {
  detail: OrderDetail;
  /** When the order was read: days left are counted from then. */
  asOf: Date;
  /** What was just changed, in words. */
  done: string | null;
  onOpen: (sheet: OpenSheet) => void;
};

/** What can be done about the order, as plain rows; deleting it comes last. */
export function OrderActions({ detail, asOf, done, onOpen }: OrderActionsProps) {
  const sources = sourceInvoicesOf(detail);
  const pdfs = sources.filter(({ file_kind }) => file_kind === 'pdf');
  const copies = detail.invoices.filter((invoice) => !sources.includes(invoice));
  return (
    <>
      {copies.length > 0 && (
        <View>
          <SectionTitle>Other files</SectionTitle>
          {copies.map((copy) => (
            <CopyRow
              key={copy.id}
              copy={copy}
              asOf={asOf}
              onDelete={() => onOpen({ kind: 'deleteCopy', invoiceId: copy.id })}
            />
          ))}
        </View>
      )}
      <View>
        {done !== null && (
          <Text tone="emerald" accessibilityLiveRegion="polite">
            {done}
          </Text>
        )}
        {pdfs.map((source) => (
          <OriginalPdfRow
            key={source.id}
            invoice={source}
            label={pdfs.length === 1 ? 'Original PDF' : `${billName(source)} PDF`}
            asOf={asOf}
          />
        ))}
        {editableLines(detail).length > 0 && (
          <ActionRow
            icon={PencilLine}
            label="Correct a value"
            onPress={() => onOpen({ kind: 'correct' })}
          />
        )}
        {sources.length > 0 && (
          <ActionRow
            icon={Flag}
            label="Something’s wrong"
            onPress={() => onOpen({ kind: 'report' })}
          />
        )}
        <ActionRow
          icon={Trash2}
          label="Delete this order"
          danger
          onPress={() => onOpen({ kind: 'deleteOrder' })}
        />
      </View>
    </>
  );
}

type CopyRowProps = { copy: InvoiceState; asOf: Date; onDelete: () => void };

/** A second copy of a bill, or a bill that the order's summary already covers. */
function CopyRow({ copy, asOf, onDelete }: CopyRowProps) {
  const name = billName(copy);
  const added = dateOf(copy.uploaded_at);
  return (
    <View style={styles.copy}>
      <View accessible style={styles.text}>
        <Text weight="medium">{name}</Text>
        <Text variant="small" tone="muted" tabular>
          {`Added ${added} · ${copyStatus(copy, asOf)}`}
        </Text>
      </View>
      <IconButton
        icon={Trash2}
        label={`Delete the ${name.toLowerCase()} added ${added}`}
        onPress={onDelete}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  copy: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    paddingVertical: tokens.space.sm,
  },
  text: { flex: 1 },
});
