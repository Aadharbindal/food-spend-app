import { StyleSheet, View } from 'react-native';

import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { exportProblem } from './settingsText';
import type { useExport } from './useExport';

export type ExportSheetProps = Pick<ReturnType<typeof useExport>, 'state' | 'start' | 'close'>;

/** What the bottom sheet says while the export is made, or when there is none. */
export function ExportSheet({ state, start, close }: ExportSheetProps) {
  const failed = state.at === 'failed';
  return (
    <View style={styles.sheet}>
      <View accessibilityLiveRegion="polite">
        <SectionTitle>
          {failed ? 'Couldn’t prepare your export' : 'Preparing your export'}
        </SectionTitle>
      </View>
      <Text tone="reading">
        {failed
          ? 'Nothing was shared.'
          : 'When it’s ready, the share menu opens so you can save or send the file.'}
      </Text>
      {failed && <ProblemText>{exportProblem(state.error)}</ProblemText>}
      <Button
        kind="primary"
        label={failed ? 'Try again' : 'Preparing'}
        loading={!failed}
        onPress={() => void start()}
      />
      <Button kind="secondary" label={failed ? 'Not now' : 'Cancel'} onPress={close} />
    </View>
  );
}

const styles = StyleSheet.create({ sheet: { gap: tokens.space.md } });
