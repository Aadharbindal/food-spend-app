import { useState } from 'react';
import { Pressable, StyleSheet, Switch, View } from 'react-native';

import { describeError } from '@/lib/errors';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { PressableRow } from '@/ui/primitives/PressableRow';
import { Text } from '@/ui/primitives/Text';
import { TextField } from '@/ui/primitives/TextField';
import { SectionTitle } from '@/ui/SectionTitle';
import { alpha, tokens } from '@/ui/tokens';

import type { OrderWrite, Report } from './mutations';
import { billName } from './orderText';
import type { InvoiceState } from './queries';

/** What can be read wrong, and the name it is reported under; null has to be put into words. */
const SUBJECTS = [
  { label: 'Dish name', field: 'items.raw_name' },
  { label: 'A price', field: 'items.line_total' },
  { label: 'Fees', field: 'fees' },
  { label: 'Total', field: 'grand_total' },
  { label: 'Date', field: 'ordered_at' },
  { label: 'Restaurant', field: 'merchant_name' },
  { label: 'Something else', field: null },
] as const;
type Subject = (typeof SUBJECTS)[number];
/** `note` in the API's FeedbackIn. */
const NOTE_LIMIT = 2000;

export type ReportFormProps = {
  /** The order's bills, at least one: the report is about one of them. */
  invoices: readonly InvoiceState[];
  write: OrderWrite<Report>;
  onSent: () => void;
};

/** "Something's wrong": what we read wrong, a note, and whether we may keep the PDF to check. */
export function ReportForm({ invoices, write, onSent }: ReportFormProps) {
  const [subject, setSubject] = useState<Subject | null>(null);
  const [note, setNote] = useState('');
  const [picked, setPicked] = useState(0);
  const invoice = invoices[picked];
  const hasPdf = invoice !== undefined && invoice.held_until !== null;
  const [keepPdf, setKeepPdf] = useState(false);
  const words = note.trim();
  const needsWords = subject?.field === null;
  const send = () => {
    if (invoice === undefined) return;
    write.run(
      {
        invoice_id: invoice.id,
        field_path: subject?.field ?? null,
        note: words === '' ? null : words,
        pin_pdf: hasPdf && keepPdf,
      },
      onSent,
    );
  };
  return (
    <View style={styles.form}>
      {invoices.length > 1 && (
        <>
          <SectionTitle>Which bill?</SectionTitle>
          <View style={styles.subjects} accessibilityRole="radiogroup">
            {invoices.map((each, index) => (
              <SubjectChip
                key={each.id}
                label={billName(each)}
                picked={index === picked}
                disabled={write.busy}
                onPress={() => setPicked(index)}
              />
            ))}
          </View>
        </>
      )}
      <SectionTitle>What’s wrong?</SectionTitle>
      <View style={styles.subjects} accessibilityRole="radiogroup">
        {SUBJECTS.map((each) => (
          <SubjectChip
            key={each.label}
            label={each.label}
            picked={each === subject}
            disabled={write.busy}
            onPress={() => setSubject(each)}
          />
        ))}
      </View>
      <TextField
        label={needsWords ? 'What did we get wrong?' : 'Add a note (optional)'}
        value={note}
        onChangeText={setNote}
        maxLength={NOTE_LIMIT}
        multiline
        editable={!write.busy}
      />
      {hasPdf && <KeepPdf kept={keepPdf} disabled={write.busy} onChange={setKeepPdf} />}
      {write.error && <ProblemText>{describeError(write.error)}</ProblemText>}
      <Button
        kind="primary"
        label="Send report"
        disabled={subject === null || (needsWords && words === '')}
        loading={write.busy}
        onPress={send}
      />
    </View>
  );
}

const KEEP = 'Keep the PDF for checking';
const KEEP_NOTE = 'If on, we keep it until we’ve checked your report, at most 60 days.';

type KeepPdfProps = { kept: boolean; disabled: boolean; onChange: (kept: boolean) => void };

/** The whole row is the switch: the one Android draws is smaller than a touch target. */
function KeepPdf({ kept, disabled, onChange }: KeepPdfProps) {
  return (
    <PressableRow
      onPress={() => onChange(!kept)}
      disabled={disabled}
      accessibilityRole="switch"
      accessibilityLabel={`${KEEP}, ${KEEP_NOTE}`}
      accessibilityState={{ checked: kept, disabled }}
      style={styles.keep}
    >
      <View style={styles.fill}>
        <Text>{KEEP}</Text>
        <Text variant="small" tone="muted">
          {KEEP_NOTE}
        </Text>
      </View>
      <View
        pointerEvents="none"
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        <Switch
          value={kept}
          disabled={disabled}
          trackColor={{ false: tokens.color.dim, true: tokens.color.emeraldDeep }}
          thumbColor={tokens.color.bone}
        />
      </View>
    </PressableRow>
  );
}

type SubjectChipProps = {
  label: string;
  picked: boolean;
  disabled: boolean;
  onPress: () => void;
};

function SubjectChip({ label, picked, disabled, onPress }: SubjectChipProps) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="radio"
      accessibilityLabel={label}
      accessibilityState={{ checked: picked, disabled }}
      style={[styles.subject, picked && styles.picked]}
    >
      <Text variant="small" weight="medium" tone={picked ? 'emerald' : 'bone'}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  form: { gap: tokens.space.md },
  fill: { flex: 1 },
  subjects: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.xs },
  subject: {
    minHeight: tokens.size.touchTarget,
    justifyContent: 'center',
    paddingHorizontal: tokens.space.md,
    borderRadius: tokens.radius.pill,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.dim,
  },
  picked: {
    borderColor: tokens.color.emerald,
    backgroundColor: alpha(tokens.color.emerald, 0.13),
  },
  keep: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.md,
    minHeight: tokens.size.touchTarget,
  },
});
