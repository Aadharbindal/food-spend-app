// Writes src/lib/licences.json: every package the app is built from, its licence and the text.
// Run `node scripts/gen-licences.mjs` after `npm ci` whenever package-lock.json changes;
// src/lib/licences.test.ts fails while the file is stale.
//
// A package's own licence file is used as it is. Some packages ship none: they get the file of a
// package from the same repository under the same licence, or else the licence's standard text
// with the author's name. A licence with no standard text here stops the script.
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const APP = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (...path) => readFileSync(join(APP, ...path), 'utf8');
const readJson = (...path) => JSON.parse(read(...path));
const clean = (text) =>
  text
    .replace(/^\uFEFF/, '')
    .replace(/\r\n?/g, '\n')
    .trim();

const APACHE = read('scripts/licences/Apache-2.0.txt');
const WARRANTY = `THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.`;

/** The standard texts (spdx.org/licenses), by SPDX name. */
const STANDARD = {
  'Apache-2.0': () => APACHE,
  MIT: (holder) => `MIT License

Copyright (c) ${holder}

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

${WARRANTY}`,
  ISC: (holder) => `ISC License

Copyright (c) ${holder}

Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted, provided that the above copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.`,
  'BSD-3-Clause': (holder) => `BSD 3-Clause License

Copyright (c) ${holder}

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.`,
  // A dedication to the public domain names no holder.
  Unlicense: () => ownText('node_modules/big-integer'),
};

/** Built into the Android app without being npm packages; React Native and Expo bring them. */
const NATIVE = [
  { name: 'AndroidX', licence: 'Apache-2.0', text: APACHE },
  { name: 'Folly', licence: 'Apache-2.0', text: APACHE },
  { name: 'Fresco', licence: 'MIT', text: STANDARD.MIT('Facebook, Inc. and its affiliates.') },
  { name: 'Geist', licence: 'OFL-1.1', text: read('assets/fonts/OFL.txt') },
  { name: 'Hermes', licence: 'MIT', text: STANDARD.MIT('Facebook, Inc. and its affiliates.') },
  { name: 'Kotlin', licence: 'Apache-2.0', text: APACHE },
  { name: 'OkHttp', licence: 'Apache-2.0', text: APACHE },
  { name: 'Skia', licence: 'BSD-3-Clause', text: STANDARD['BSD-3-Clause']('2011 Google Inc.') },
];

/** The text of the licence file in `folder`, or undefined. */
function ownText(folder) {
  const file = readdirSync(join(APP, folder))
    .sort()
    .find((name) => /^(licen[cs]e|copying)/i.test(name));
  return file && read(folder, file);
}

function repositoryOf({ repository }) {
  const url = typeof repository === 'string' ? repository : repository?.url;
  return url?.replace(/^git\+/, '').replace(/\.git$/, '');
}

const shipped = Object.entries(readJson('package-lock.json').packages)
  .filter(([path, entry]) => path && !entry.dev && !entry.devOptional && !entry.optional)
  .map(([folder, { version, license }]) => {
    if (!existsSync(join(APP, folder))) throw new Error(`${folder} is missing: run npm ci`);
    if (!license) throw new Error(`${folder} declares no licence`);
    const manifest = readJson(folder, 'package.json');
    return {
      name: folder.replace(/^.*node_modules\//, ''),
      version,
      licence: license,
      text: ownText(folder),
      repository: repositoryOf(manifest),
      holder: (manifest.author?.name ?? manifest.author)?.replace(/\s*<.*/, ''),
    };
  });

function textFor(entry) {
  if (entry.text) return entry.text;
  const sibling = shipped.find(
    ({ text, repository, licence }) =>
      text && repository && repository === entry.repository && licence === entry.licence,
  );
  if (sibling) return sibling.text;
  // "(MIT OR Apache-2.0)" leaves the choice to us.
  const known = entry.licence.split(/[()\s]+|OR/).find((name) => name in STANDARD);
  if (!known) throw new Error(`${entry.name}: no text for the licence ${entry.licence}`);
  return STANDARD[known](entry.holder ?? `the ${entry.name} contributors`);
}

const texts = [];
const listed = new Map();
for (const entry of [...shipped, ...NATIVE.map((native) => ({ ...native, version: '' }))]) {
  const text = clean(textFor(entry));
  if (!texts.includes(text)) texts.push(text);
  const { name, version, licence } = entry;
  // The same version can be installed in several folders.
  listed.set(`${name} ${version}`, { name, version, licence, text: texts.indexOf(text) });
}
const packages = [...listed.values()].sort(
  (a, b) => a.name.localeCompare(b.name, 'en') || a.version.localeCompare(b.version, 'en'),
);
writeFileSync(
  join(APP, 'src/lib/licences.json'),
  `${JSON.stringify({ packages, texts }, null, 2)}\n`,
);
console.log(`${packages.length} packages, ${texts.length} texts`);
