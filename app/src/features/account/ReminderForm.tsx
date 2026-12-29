import { useState } from 'react';
import { Linking, Pressable, StyleSheet, View } from 'react-native';

import type { ReminderTime } from '@/lib/phoneSettings';
import { dayName, reminderText, timeAt, TIMES, timeText } from '@/lib/reminder';
import { tick } from '@/ui/haptics';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { dimmed } from '@/ui/primitives/pressed';
import { StepSlider } from '@/ui/primitives/StepSlider';
import { Text } from '@/ui/primitives/Text';
import { TextLink } from '@/ui/primitives/TextLink';
import { SheetActions } from '@/ui/SheetActions';
import { SectionTitle } from '@/ui/SectionTitle';
import { tokens } from '@/ui/tokens';

/** Sunday evening: the week's orders are all there. */
const FIRST: ReminderTime = { weekday: 0, hour: 19, minute: 0 };
/** The week as people here read it: Monday first. */
const WEEK = [1, 2, 3, 4, 5, 6, 0];

export type ReminderFormProps = {
  reminder: ReminderTime | null;
  /** Asks Android whether the app may notify. */
  ask: () => Promise<boolean>;
  /** Null: no reminder. */
  onSave: (reminder: ReminderTime | null) => Promise<void>;
  onClose: () => void;
};

/** In a sheet: on which day and at what time the reminder comes. */
export function ReminderForm({ reminder, ask, onSave, onClose }: ReminderFormProps) {
  const [time, setTime] = useState(reminder ?? FIRST);
  const [problem, setProblem] = useState<'blocked' | 'failed' | null>(null);
  const save = async (next: ReminderTime | null) => {
    setProblem(null);
    if (next !== null && !(await ask())) return setProblem('blocked');
    await onSave(next).then(onClose, () => setProblem('failed'));
  };
  return (
    <View style={styles.form}>
      <View>
        <SectionTitle>Weekly reminder</SectionTitle>
        <Text variant="small" tone="muted">
          “Add this week’s invoices.” This phone makes it; nothing is sent to us.
        </Text>
      </View>
      <View style={styles.week} accessibilityRole="radiogroup">
        {WEEK.map((weekday) => {
          const picked = weekday === time.weekday;
          return (
            <Pressable
              key={weekday}
              onPress={() => {
                tick();
                setTime({ ...time, weekday });
              }}
              accessibilityRole="radio"
              accessibilityLabel={dayName(weekday)}
              accessibilityState={{ checked: picked }}
              style={(state) => [styles.day, picked && styles.picked, dimmed(state)]}
            >
              <Text
                variant="small"
                weight="semibold"
                tone={picked ? 'ink' : 'bone'}
                maxFontSizeMultiplier={tokens.font.maxScale.cell}
              >
                {dayName(weekday).slice(0, 2)}
              </Text>
            </Pressable>
          );
        })}
      </View>
      <View>
        <Text variant="h2" tabular style={styles.centred}>
          {reminderText(time)}
        </Text>
        <StepSlider
          label="Time"
          value={time.hour * 2 + time.minute / 30}
          max={TIMES - 1}
          valueText={timeText(time)}
          onChange={(index) => setTime((now) => ({ ...now, ...timeAt(index) }))}
        />
      </View>
      {problem === 'blocked' && (
        <View>
          <ProblemText>Android doesn’t let Spendish show notifications.</ProblemText>
          <TextLink
            label="Open the phone’s settings"
            align="start"
            onPress={() => void Linking.openSettings()}
          />
        </View>
      )}
      {problem === 'failed' && <ProblemText>That couldn’t be saved. Try again.</ProblemText>}
      <SheetActions
        leave={
          reminder === null
            ? { label: 'Not now', onPress: onClose }
            : { label: 'Turn off', onPress: () => void save(null) }
        }
        go={{ label: 'Save', disabled: false, onPress: () => void save(time) }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: tokens.space.lg },
  week: { flexDirection: 'row', gap: tokens.space.xxs },
  day: {
    flex: 1,
    height: tokens.size.touchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: tokens.radius.md,
    borderWidth: tokens.size.hairline,
    borderColor: tokens.color.glassBorder,
    backgroundColor: tokens.color.glassFrom,
  },
  picked: { backgroundColor: tokens.color.porcelain, borderColor: tokens.color.porcelain },
  centred: { textAlign: 'center' },
});
