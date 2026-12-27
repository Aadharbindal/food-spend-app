/** `licences.json` (scripts/gen-licences.mjs) names every package the app is built from. */
import { packages as locked } from '../../package-lock.json';
import { packages, texts } from './licences.json';

type Locked = { version?: string; dev?: boolean; devOptional?: boolean; optional?: boolean };

/** Optional packages are tools for one kind of computer: they never reach the phone. */
const shipped = Object.entries(locked as Record<string, Locked>)
  .filter(([path, entry]) => path !== '' && !entry.dev && !entry.devOptional && !entry.optional)
  .map(([path, { version }]) => `${path.replace(/^.*node_modules\//, '')} ${version}`);

/** Built into the app without being npm packages, so they carry no version here. */
const native = packages.filter(({ version }) => version === '').map(({ name }) => name);

it('lists every package of the lockfile, once (run `node scripts/gen-licences.mjs`)', () => {
  const listed = packages
    .filter(({ version }) => version !== '')
    .map(({ name, version }) => `${name} ${version}`);
  expect(listed.sort()).toEqual([...new Set(shipped)].sort());
});

it('gives each one a licence and its text, and stores a text once', () => {
  for (const { licence, text } of packages) {
    expect(licence).not.toBe('');
    expect(texts[text]?.trim()).toBeTruthy();
  }
  expect(new Set(texts).size).toBe(texts.length);
  expect(new Set(packages.map(({ text }) => text)).size).toBe(texts.length);
});

it('names the font and the Android libraries inside the app', () => {
  expect(native).toEqual(
    expect.arrayContaining(['AndroidX', 'Fresco', 'Geist', 'Hermes', 'OkHttp', 'Skia']),
  );
  const geist = packages.find(({ name }) => name === 'Geist');
  expect(texts[geist?.text ?? -1]).toContain('SIL OPEN FONT LICENSE');
});
