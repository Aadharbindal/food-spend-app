import { Pressable, StyleSheet, View } from 'react-native';

import { tokens } from '../tokens';
import { dimmed } from './pressed';
import { Text } from './Text';

export type TextLinkProps = {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  /** Which side of its parent it sits on. */
  align?: 'center' | 'start';
  /** Emerald and without the pill: beside a title, where its place says what it is. */
  plain?: boolean;
  /** `link` when it opens another screen; `button` when it does something here. */
  role?: 'button' | 'link';
};

/** A small glass pill with words: the lesser action next to a button. */
export function TextLink({
  label,
  onPress,
  disabled = false,
  align = 'center',
  plain = false,
  role = 'button',
}: TextLinkProps) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole={role}
      accessibilityLabel={label}
      accessibilityState={{ disabled }}
      style={(state) => [styles.link, align === 'start' && styles.start, dimmed(state)]}
    >
      <View style={!plain && styles.pill}>
        <Text
          variant="small"
          weight="semibold"
          tone={disabled ? 'muted' : plain ? 'emerald' : 'bone'}
          style={align === 'center' && styles.centred}
        >
          {label}
        </Text>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  link: {
    minHeight: tokens.size.touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
  },
  start: { alignSelf: 'flex-start' },
  pill: {
    minHeight: tokens.size.pill,
    justifyContent: 'center',
    paddingHorizontal: tokens.space.md,
    paddingVertical: tokens.space.xxs,
    borderRadius: tokens.radius.pill,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.glassFrom,
  },
  centred: { textAlign: 'center' },
});
