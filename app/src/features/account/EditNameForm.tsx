import { useState } from 'react';
import { StyleSheet, View } from 'react-native';

import { cleanName, NAME_MAX } from '@/lib/profileName';
import { Button } from '@/ui/primitives/Button';
import { TextField } from '@/ui/primitives/TextField';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

export type EditNameFormProps = { name: string | null; onSave: (name: string | null) => void };

/** In a sheet on Account. An empty name takes the name away. */
export function EditNameForm({ name, onSave }: EditNameFormProps) {
  const [typed, setTyped] = useState(name ?? '');
  const save = () => onSave(cleanName(typed));
  return (
    <View style={styles.form}>
      <SectionTitle>Your name</SectionTitle>
      <TextField
        label="What should we call you?"
        value={typed}
        onChangeText={setTyped}
        maxLength={NAME_MAX}
        autoComplete="name-given"
        autoCapitalize="words"
        returnKeyType="done"
        onSubmitEditing={save}
      />
      <Button kind="primary" label="Save" onPress={save} />
    </View>
  );
}

const styles = StyleSheet.create({ form: { gap: tokens.space.md } });
