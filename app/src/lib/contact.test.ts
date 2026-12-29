import { Linking } from 'react-native';

import { CONTACT_EMAIL, writeToUs } from './contact';
import { NOTICE } from './notice';

jest.mock('./config', () => ({ config: { appVersion: '1.2.3' } }));

it('is the contact of the privacy notice', () => {
  expect(JSON.stringify(NOTICE)).toContain(CONTACT_EMAIL);
});

it('opens an email to us that names the version, and nothing about the user', async () => {
  const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
  await writeToUs();
  const url = new URL(open.mock.calls[0]?.[0] ?? '');
  expect(url.protocol + url.pathname).toBe(`mailto:${CONTACT_EMAIL}`);
  expect(decodeURIComponent(url.search)).toBe('?subject=Spendish 1.2.3');
});
