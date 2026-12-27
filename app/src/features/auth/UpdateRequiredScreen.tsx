import Constants from 'expo-constants';
import { router } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { Linking, StyleSheet, View } from 'react-native';

import { WayOutScreen } from '@/features/settings/WayOutScreen';
import { config } from '@/lib/config';
import { Button } from '@/ui/primitives/Button';
import { GlassCard } from '@/ui/primitives/GlassCard';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { StateScreen } from '@/ui/StateScreen';
import { tokens } from '@/ui/tokens';

import { useAuthGate } from './AuthGate';

const PACKAGE = Constants.expoConfig?.android?.package ?? '';

/** The Play Store app, or its website on a phone without it. */
async function openStore(): Promise<void> {
  try {
    await Linking.openURL(`market://details?id=${PACKAGE}`);
  } catch {
    await Linking.openURL(`https://play.google.com/store/apps/details?id=${PACKAGE}`);
  }
}

type Source = { label: string; open: () => Promise<unknown>; failed: string };

/** Where this build gets its updates: testers from a link of ours, everybody else from Google Play. */
function updateSource(): Source {
  const { updateUrl } = config;
  if (updateUrl === undefined) {
    return {
      label: 'Update on Google Play',
      open: openStore,
      failed: 'Google Play couldn’t be opened. Open it and search for Spendish.',
    };
  }
  return {
    label: 'Get the new version',
    open: () => Linking.openURL(updateUrl),
    failed: 'The download page couldn’t be opened. Ask whoever invited you for the new version.',
  };
}

/**
 * The API no longer serves this version of the app, or serves a notice it does not hold. A phone may
 * be too old for the update, so the notice, signing out and deleting the account need none.
 */
export function UpdateRequiredScreen() {
  const { signedIn } = useAuthGate();
  return signedIn ? (
    <WayOutScreen>{(wayOut) => <Update wayOut={wayOut} />}</WayOutScreen>
  ) : (
    <Update />
  );
}

function Update({ wayOut }: { wayOut?: ReactNode }) {
  const { accountDeleted } = useAuthGate();
  const [failed, setFailed] = useState(false);
  const source = updateSource();
  const update = () => {
    setFailed(false);
    source.open().catch(() => setFailed(true));
  };
  return (
    <StateScreen
      art={<Versions />}
      title="Time to update"
      body={
        accountDeleted
          ? 'Your account is deleted. To use Spendish again, update it first.'
          : 'This version can’t upload or sync any more. Update to keep going. Your data is safe.'
      }
      footer={
        <>
          {failed && <ProblemText>{source.failed}</ProblemText>}
          <Button kind="primary" label={source.label} onPress={update} />
          <TextLink
            role="link"
            label="Read the privacy notice"
            onPress={() => router.navigate('/notice')}
          />
          {wayOut}
          <Text variant="caption" tone="muted" style={styles.version}>
            You have version {config.appVersion}
          </Text>
        </>
      }
    />
  );
}

/** The old version, struck out, with the new one in front of it. */
function Versions() {
  return (
    <View
      style={styles.versions}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <GlassCard style={[styles.tile, styles.old]}>
        <Text variant="h2" tone="muted" tabular maxFontSizeMultiplier={1} style={styles.struck}>
          {config.appVersion}
        </Text>
      </GlassCard>
      <View style={[styles.tile, styles.new]}>
        <Text variant="h2" tone="ink" maxFontSizeMultiplier={1}>
          New
        </Text>
      </View>
    </View>
  );
}

const { tile } = tokens.size.stateTile;
const styles = StyleSheet.create({
  versions: { flexDirection: 'row', marginBottom: tokens.space.xl },
  tile: {
    width: tile,
    height: tile,
    borderRadius: tokens.radius.sheet,
    alignItems: 'center',
    justifyContent: 'center',
  },
  old: { transform: [{ rotate: '-8deg' }], marginRight: -tokens.space.lg },
  new: {
    marginTop: tokens.space.xxl,
    transform: [{ rotate: '6deg' }],
    backgroundColor: tokens.color.bone,
  },
  struck: { textDecorationLine: 'line-through' },
  version: { textAlign: 'center' },
});
