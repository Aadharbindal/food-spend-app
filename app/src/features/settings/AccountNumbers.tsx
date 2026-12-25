import type { UseQueryResult } from '@tanstack/react-query';
import { StyleSheet, View } from 'react-native';

import { ProblemText } from '@/ui/primitives/ProblemText';
import { Skeleton } from '@/ui/primitives/Skeleton';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { tokens } from '@/ui/tokens';

import type { AccountCounts } from './queries';

const LABELS: [keyof AccountCounts, string][] = [
  ['orders', 'orders'],
  ['invoices', 'invoices'],
  ['pdfs', 'PDFs held'],
];

/** How much the account holds. A number that could not be read is a dash, never a zero. */
export function AccountNumbers({ query }: { query: UseQueryResult<AccountCounts> }) {
  const { data, isError, refetch } = query;
  const failed = data === undefined && isError;
  return (
    <View>
      <View
        style={styles.row}
        accessible={data === undefined && !failed}
        accessibilityLabel={data === undefined && !failed ? 'Loading your numbers' : undefined}
      >
        {LABELS.map(([key, label]) => (
          <View key={key} style={styles.number} accessible={data !== undefined}>
            {data === undefined && !failed ? (
              <Skeleton width={tokens.space.xxxl} height={tokens.size.h2.lineHeight} />
            ) : (
              <Text variant="h2" weight="bold" tabular>
                {data === undefined ? '–' : String(data[key])}
              </Text>
            )}
            <Text variant="small" tone="muted">
              {label}
            </Text>
          </View>
        ))}
      </View>
      {failed && (
        <View style={styles.failed}>
          <ProblemText>Couldn’t load your counts.</ProblemText>
          <TextLink label="Try again" align="start" onPress={() => void refetch()} />
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: tokens.space.lg },
  number: { flexGrow: 1 },
  failed: { marginTop: tokens.space.sm },
});
