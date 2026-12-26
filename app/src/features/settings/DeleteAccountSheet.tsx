import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import { useOnline } from '@/lib/connection';
import { describeError } from '@/lib/errors';
import { Button } from '@/ui/primitives/Button';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';
import { useKeyboardVisible } from '@/ui/useKeyboardVisible';

import { ConfirmItsYou } from './ConfirmItsYou';
import type { AccountCounts } from './queries';
import { whatGoes, WHAT_STAYS } from './settingsText';
import type { useDeleteAccount } from './useDeleteAccount';

export type DeleteAccountSheetProps = {
  deletion: ReturnType<typeof useDeleteAccount>;
  email: string;
  counts: AccountCounts | undefined;
  /** Without it the export is not offered: the API gives none while a consent is outstanding. */
  onExportFirst?: () => void;
};

/** Everything between "Delete account" and the account being gone, in the one bottom sheet. */
export function DeleteAccountSheet(props: DeleteAccountSheetProps) {
  return (
    <View style={styles.sheet}>
      <Step {...props} />
    </View>
  );
}

function Step({ deletion, email, counts, onExportFirst }: DeleteAccountSheetProps) {
  const { state, confirm, signedInAgain, alreadyGone, close } = deletion;
  const online = useOnline();
  const typing = useKeyboardVisible();
  const keep = <Button kind="secondary" label="Keep my account" onPress={close} />;
  const tryAgain = (
    <Button
      kind="danger"
      label={online ? 'Try again' : 'Connect to try again'}
      disabled={!online}
      onPress={confirm}
    />
  );
  switch (state.at) {
    case 'closed':
      return null;
    case 'ask':
      return (
        <>
          <SectionTitle>Delete your account?</SectionTitle>
          <Text tone="reading">{whatGoes(counts)}</Text>
          <Text variant="small" tone="muted">
            {WHAT_STAYS}
          </Text>
          <TextLink
            role="link"
            label="Read the privacy notice"
            onPress={() => router.navigate('/notice')}
          />
          {onExportFirst && (
            <TextLink label="Export my data first" disabled={!online} onPress={onExportFirst} />
          )}
          {!online && <ProblemText>Offline. Deleting needs internet.</ProblemText>}
          <Button
            kind="danger"
            label={online ? 'Delete everything' : 'Connect to delete your account'}
            disabled={!online}
            onPress={confirm}
          />
          {keep}
        </>
      );
    case 'signIn':
      return (
        <>
          <ConfirmItsYou email={email} onConfirmed={signedInAgain} onGone={alreadyGone} />
          {/* Over a keyboard there is seldom room for all of it, and half a button looks broken.
              Meanwhile Back and the scrim lead out, and without the keyboard it is here again. */}
          {!typing && keep}
        </>
      );
    case 'deleting':
      return (
        <>
          <View accessibilityLiveRegion="polite">
            <SectionTitle>Deleting your account…</SectionTitle>
          </View>
          <Text tone="reading">Keep the app open. This takes a few seconds.</Text>
          <Button kind="danger" label="Deleting" loading onPress={confirm} />
        </>
      );
    case 'unsure':
      return (
        <>
          <SectionTitle>We don’t know yet if it’s deleted</SectionTitle>
          <ProblemText>No answer came back. Connect and try again: that finishes it.</ProblemText>
          {tryAgain}
          <Button kind="secondary" label="Not now" onPress={close} />
        </>
      );
    case 'failed':
      return (
        <>
          <SectionTitle>We couldn’t finish deleting your account</SectionTitle>
          <ProblemText>{describeError(state.error)}</ProblemText>
          {tryAgain}
          <Button kind="secondary" label="Not now" onPress={close} />
        </>
      );
  }
}

const styles = StyleSheet.create({ sheet: { gap: tokens.space.md } });
