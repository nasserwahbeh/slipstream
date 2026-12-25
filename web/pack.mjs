// SPDX-License-Identifier: Apache-2.0
// Puts page.html, the scripts, the programs and the simulation into one file.    node web/pack.mjs chip.wasm > web/index.html
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { MENU } from './programs.js';

const text = (path) => readFileSync(new URL(path, import.meta.url), 'utf8').replaceAll('\r\n', '\n');

export function pack(wasm) {
  // The scripts import each other in this order. In one file they need no import and no export.
  const script = ['chip.js', 'signals.js', 'asm.js', 'outside.js', 'programs.js', 'scope.js', 'page.js'].map((f) => text(f)
    .replace('// SPDX-License-Identifier: Apache-2.0\n', `// ================ web/${f}\n`).replace(/^import .*\n/gm, '').replace(/^export /gm, '')).join('\n');
  const programs = Object.fromEntries(MENU.flatMap((g) => g.programs).map((p) => [p.file, text(`../${p.file}`)]));
  const parts = [`<script type="application/json" id="programs">${JSON.stringify(programs).replaceAll('<', '\\u003c')}</script>`,
    `<script type="application/wasm" id="chip">${Buffer.from(wasm).toString('base64')}</script>`,
    `<script type="module">\n${script}</script>`];
  return text('page.html').replace('<!-- parts -->', () => parts.join('\n'));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) process.stdout.write(pack(readFileSync(process.argv[2])));
