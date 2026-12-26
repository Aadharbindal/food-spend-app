import { Pressable, StyleSheet } from 'react-native';

import { tokens } from '../tokens';
import { dimmed } from './pressed';
import { Text } from './Text';

export type TextLinkProps = {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  /** Which side of its parent it sits on. */
  align?: 'center' | 'start';
  /** Emerald and not underlined: beside a title, where its place says what it is. */
  plain?: boolean;
  /** `link` when it opens another screen; `button` when it does something here. */
  role?: 'button' | 'link';
};

/** An underlined line of text to press: the lesser action next to a button. */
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
      <Text
        variant={plain ? 'small' : 'body'}
        weight={plain ? 'semibold' : 'medium'}
        tone={disabled ? 'muted' : plain ? 'emerald' : 'bone'}
        style={[!plain && styles.label, align === 'center' && styles.centred]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  link: {
    minHeight: tokens.size.touchTarget,
    // Only seen when large text wraps: keeps the lines off the next control.
    paddingVertical: tokens.space.xs,
    alignItems: 'center',
    justifyContent: 'center',
  },
  start: { alignSelf: 'flex-start' },
  label: { textDecorationLine: 'underline' },
  centred: { textAlign: 'center' },
});
