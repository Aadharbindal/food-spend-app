import { router } from 'expo-router';
import { Image, Pressable, StyleSheet, View, type ImageSourcePropType } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useProfile } from '@/features/account/useProfile';
import { tick } from '@/ui/haptics';
import { Avatar } from '@/ui/primitives/Avatar';
import { GradientFill } from '@/ui/primitives/GradientFill';
import { dimmed } from '@/ui/primitives/pressed';
import { Text } from '@/ui/primitives/Text';
import { alpha, shadow, tokens } from '@/ui/tokens';
import { useKeyboardVisible } from '@/ui/useKeyboardVisible';

export type Tab = 'home' | 'orders' | 'insights' | 'account';

const BALL = require('../../../assets/visuals/plus-ball.webp');
const PLUS = require('../../../assets/visuals/plus.webp');

type Entry = {
  tab: Tab;
  label: string;
  href: '/' | '/orders' | '/insights' | '/account';
  /** The 3D icon of the open tab and of one that is not; Account has the avatar. */
  icon?: { on: ImageSourcePropType; off: ImageSourcePropType };
};

const LEFT: Entry[] = [
  {
    tab: 'home',
    label: 'Home',
    href: '/',
    icon: {
      on: require('../../../assets/visuals/tab-home.webp'),
      off: require('../../../assets/visuals/tab-home-off.webp'),
    },
  },
  {
    tab: 'orders',
    label: 'Orders',
    href: '/orders',
    icon: {
      on: require('../../../assets/visuals/tab-orders.webp'),
      off: require('../../../assets/visuals/tab-orders-off.webp'),
    },
  },
];
const RIGHT: Entry[] = [
  {
    tab: 'insights',
    label: 'Insights',
    href: '/insights',
    icon: {
      on: require('../../../assets/visuals/tab-insights.webp'),
      off: require('../../../assets/visuals/tab-insights-off.webp'),
    },
  },
  { tab: 'account', label: 'Account', href: '/account' },
];

const { tabBar } = tokens.size;

/** The page fades out behind the menu, so nothing of it shows below. */
const FADE = [alpha(tokens.color.ink, 0), tokens.color.ink];
const FADE_AT = [0, 0.6];

export type TabBarProps = {
  tab: Tab;
  /** Under the page instead of over it: for a page that is one message with its buttons. */
  docked: boolean;
};

/** The menu: the four tabs, and the "+" that adds invoices in the middle. */
export function TabBar({ tab, docked }: TabBarProps) {
  const insets = useSafeAreaInsets();
  // Over the keyboard it would cover what is being searched.
  if (useKeyboardVisible()) return null;
  return (
    <View
      testID="tab-bar"
      style={[
        styles.place,
        docked ? styles.docked : styles.floating,
        { paddingBottom: insets.bottom + tabBar.gap },
      ]}
      pointerEvents="box-none"
    >
      {!docked && <GradientFill colors={FADE} positions={FADE_AT} />}
      <View style={styles.bar}>
        <GradientFill
          colors={[tokens.color.skeletonHighlight, tokens.color.sheetFrom]}
          radius={tokens.radius.sheet}
        />
        {LEFT.map((entry) => (
          <TabButton key={entry.tab} {...entry} open={entry.tab === tab} />
        ))}
        <AddButton />
        {RIGHT.map((entry) => (
          <TabButton key={entry.tab} {...entry} open={entry.tab === tab} />
        ))}
      </View>
    </View>
  );
}

function TabButton({ tab, label, href, icon, open }: Entry & { open: boolean }) {
  const { initial } = useProfile();
  return (
    <Pressable
      onPress={() => {
        if (open) return;
        tick();
        router.navigate(href);
      }}
      accessibilityRole="tab"
      accessibilityLabel={label}
      accessibilityState={{ selected: open }}
      style={(state) => [styles.tab, dimmed(state)]}
    >
      <View style={styles.icon}>
        {icon === undefined ? (
          <Avatar size="tab" initial={initial} quiet={!open} />
        ) : (
          <Image
            source={open ? icon.on : icon.off}
            style={tab === 'home' ? styles.house : styles.picture}
            fadeDuration={0}
          />
        )}
      </View>
      <Text
        variant="caption"
        weight={open ? 'semibold' : 'medium'}
        tone={open ? 'bone' : 'muted'}
        numberOfLines={1}
        maxFontSizeMultiplier={tokens.font.maxScale.cell}
      >
        {label}
      </Text>
    </Pressable>
  );
}

function AddButton() {
  return (
    <Pressable
      onPress={() => {
        tick();
        router.navigate('/upload');
      }}
      accessibilityRole="button"
      accessibilityLabel="Add invoices"
      style={(state) => [styles.add, dimmed(state)]}
    >
      <Image source={BALL} style={styles.ball} fadeDuration={0} />
      <Image source={PLUS} style={styles.plus} fadeDuration={0} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  place: { paddingHorizontal: tokens.space.screen },
  floating: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  docked: { paddingTop: tabBar.lift },
  bar: {
    flexDirection: 'row',
    alignItems: 'center',
    height: tabBar.height,
    paddingHorizontal: tokens.space.xxs,
    borderRadius: tokens.radius.sheet,
    borderWidth: tokens.size.hairline,
    borderColor: alpha(tokens.color.white, 0.12),
    boxShadow: shadow('menu', tokens.color.black),
  },
  tab: { flex: 1, height: '100%', alignItems: 'center', justifyContent: 'center' },
  icon: { height: tabBar.icon + tokens.space.xxs, justifyContent: 'center' },
  picture: { width: tabBar.icon, height: tabBar.icon },
  house: {
    width: tabBar.house,
    height: tabBar.house,
    marginVertical: (tabBar.icon - tabBar.house) / 2,
  },
  add: {
    width: tabBar.add,
    height: tabBar.add,
    marginTop: -tabBar.lift,
    marginHorizontal: tokens.space.xxs,
    borderRadius: tokens.radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    // A dark edge, so that it stands clear of the bar.
    boxShadow: `0 0 0 5px ${tokens.color.ink}, ${shadow('button', tokens.color.emerald)}`,
  },
  ball: { position: 'absolute', width: tabBar.add, height: tabBar.add },
  plus: { width: tabBar.plus, height: tabBar.plus },
});
