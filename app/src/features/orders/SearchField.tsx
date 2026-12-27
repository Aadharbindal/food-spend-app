import { Search, X } from 'lucide-react-native';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';

import { Icon } from '@/ui/primitives/Icon';
import { tokens } from '@/ui/tokens';

/** How far a finger may miss the box, above and below, to still hit it. */
const REACH = (tokens.size.touchTarget - tokens.size.search) / 2;

export type SearchFieldProps = { value: string; onChange: (text: string) => void };

/** What to look for: a dish or a restaurant. */
export function SearchField({ value, onChange }: SearchFieldProps) {
  return (
    <View style={styles.field}>
      <Icon icon={Search} color="muted" />
      <TextInput
        value={value}
        onChangeText={onChange}
        accessibilityLabel="Search dishes and restaurants"
        placeholder="Search a dish or restaurant"
        placeholderTextColor={tokens.color.muted}
        selectionColor={tokens.color.emerald}
        autoCorrect={false}
        returnKeyType="search"
        hitSlop={{ top: REACH, bottom: REACH }}
        style={styles.input}
      />
      {value !== '' && (
        <Pressable
          onPress={() => onChange('')}
          accessibilityRole="button"
          accessibilityLabel="Clear search"
          hitSlop={{ top: REACH, bottom: REACH }}
          style={styles.clear}
        >
          <Icon icon={X} color="muted" />
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  field: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: tokens.space.sm,
    minHeight: tokens.size.search,
    paddingLeft: tokens.space.md,
    borderRadius: tokens.radius.lg,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.graphite,
  },
  input: {
    ...tokens.size.body,
    // A set line height clips the text of a single-line field on Android.
    lineHeight: undefined,
    flex: 1,
    minHeight: tokens.size.search,
    // Android's own padding would make the box taller again.
    paddingVertical: 0,
    color: tokens.color.bone,
    fontFamily: tokens.font.family,
    fontWeight: tokens.font.weight.medium,
  },
  clear: {
    width: tokens.size.touchTarget,
    height: tokens.size.search,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
