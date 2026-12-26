import { NOTICE } from './notice';

/** Jest's module scope has `__dirname`; the app's types (no Node) do not declare it. */
declare const __dirname: string;

const { readFileSync } = jest.requireActual<{ readFileSync: (path: string) => Uint8Array }>('fs');
const { join } = jest.requireActual<{ join: (...parts: string[]) => string }>('path');
const { createHash } = jest.requireActual<{
  createHash: (name: string) => {
    update: (data: Uint8Array | string) => { digest: (encoding: 'hex') => string };
  };
}>('crypto');

const REPO_ROOT = join(__dirname, '../../..');
const published = readFileSync(join(REPO_ROOT, 'docs/legal/privacy-notice-v1.md'));
const env = String(readFileSync(join(REPO_ROOT, 'api/.env.example')));

const sha256 = (data: Uint8Array | string) => createHash('sha256').update(data).digest('hex');
const setting = (name: string) => new RegExp(`^${name}=(.*)$`, 'm').exec(env)?.[1]?.trim();

describe('the bundled privacy notice', () => {
  it('the bundled notice hash equals CONSENT_NOTICE_SHA256 in api/.env.example and the SHA-256 of docs/legal/privacy-notice-v1.md', () => {
    expect(NOTICE.sha256).toBe(setting('CONSENT_NOTICE_SHA256'));
    expect(NOTICE.sha256).toBe(sha256(published));
  });

  it('shows the very text the hash was taken from', () => {
    // If this fails, run: bash app/scripts/sync-notice.sh
    expect(sha256(NOTICE.text)).toBe(NOTICE.sha256);
  });

  it('carries the version the API expects and the text names', () => {
    expect(NOTICE.version).toBe(setting('CONSENT_NOTICE_VERSION'));
    expect(NOTICE.text).toContain(`Version: ${NOTICE.version}\n`);
  });
});
