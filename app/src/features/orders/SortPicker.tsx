import { Check } from 'lucide-react-native';
import { Pressable, StyleSheet, View } from 'react-native';

import type { OrderSort } from '@/lib/orderSearch';
import { tick } from '@/ui/haptics';
import { Icon } from '@/ui/primitives/Icon';
import { ROW_RIPPLE } from '@/ui/primitives/ripple';
import { Text } from '@/ui/primitives/Text';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

import { SORTS } from './OrderFilters';

const ORDER = Object.keys(SORTS) as OrderSort[];

export type SortPickerProps = { selected: OrderSort; onPick: (sort: OrderSort) => void };

/** In a sheet: which orders come first. */
export function SortPicker({ selected, onPick }: SortPickerProps) {
  return (
    <View>
      <SectionTitle>Show first</SectionTitle>
      {ORDER.map((sort) => (
        <Pressable
          key={sort}
          onPress={() => {
            tick();
            onPick(sort);
          }}
          accessibilityRole="radio"
          accessibilityLabel={SORTS[sort]}
          accessibilityState={{ checked: sort === selected }}
          android_ripple={ROW_RIPPLE}
          style={styles.row}
        >
          <Text weight="medium">{SORTS[sort]}</Text>
          {sort === selected && <Icon icon={Check} color="emerald" />}
        </Pressable>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    minHeight: tokens.size.field,
  },
});
