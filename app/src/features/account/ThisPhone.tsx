import { useState } from 'react';

import { askForDeviceLock } from '@/lib/deviceLock';
import type { PhoneSettings } from '@/lib/phoneSettings';
import { reminderText } from '@/lib/reminder';
import { ActionRow } from '@/ui/ActionRow';
import { ProblemText } from '@/ui/primitives/ProblemText';
import { SwitchRow } from '@/ui/primitives/SwitchRow';
import { RowGroup } from '@/ui/RowGroup';

const NOT_SAVED = 'That couldn’t be saved on this phone. Try again.';
const NO_LOCK = 'This phone has no screen lock. Set one in the phone’s settings first.';

export type ThisPhoneProps = {
  settings: PhoneSettings;
  change: (part: Partial<PhoneSettings>) => Promise<void>;
  /** Whether Android lets the app notify; undefined while that is not known. */
  mayNotify: boolean | undefined;
  onReminder: () => void;
};

/** What the user has set for this phone. */
export function ThisPhone({ settings, change, mayNotify, onReminder }: ThisPhoneProps) {
  const [problem, setProblem] = useState<string | null>(null);
  const save = async (part: Partial<PhoneSettings>) => {
    setProblem(null);
    await change(part).catch(() => setProblem(NOT_SAVED));
  };
  const setLock = async (locked: boolean) => {
    setProblem(null);
    const answer = await askForDeviceLock(locked ? 'Turn on app lock' : 'Turn off app lock');
    if (answer === 'refused') return;
    if (answer === 'none' && locked) return setProblem(NO_LOCK);
    await save({ locked });
  };
  const { locked, amountsHidden, reminder } = settings;
  return (
    <RowGroup title="This phone">
      <SwitchRow
        label="App lock"
        note={
          locked
            ? 'Opens with your fingerprint, face or PIN. Screenshots are off too.'
            : 'Open Spendish with your fingerprint, face or PIN'
        }
        on={locked}
        onChange={(on) => void setLock(on)}
      />
      <SwitchRow
        label="Hide amounts"
        note="Every amount reads ₹••••"
        on={amountsHidden}
        onChange={(on) => void save({ amountsHidden: on })}
      />
      <ActionRow
        label="Weekly reminder"
        notes={[
          reminder === null
            ? 'Off'
            : mayNotify === false
              ? 'Blocked in the phone’s settings'
              : reminderText(reminder),
        ]}
        onPress={onReminder}
      />
      {problem !== null && <ProblemText>{problem}</ProblemText>}
    </RowGroup>
  );
}
