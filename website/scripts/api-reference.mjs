import { readFileSync, writeFileSync } from 'node:fs';

// Keep a portable handbook extract for website-only builds.
const rows = [
  ['buttons', '../../beamng.cad/UI/button_help.json'],
  ['catalog', '../../beamng.cad/FramePipeline/api_operations.json'],
];
const reference = Object.fromEntries(rows.map(([key, path]) => [
  key, JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8')),
]));
const destination = new URL('../src/data/api-reference.json', import.meta.url);
const rendered = JSON.stringify(reference, null, 2) + '\n';
if (process.argv.includes('--write')) writeFileSync(destination, rendered);
else if (readFileSync(destination, 'utf8').replaceAll('\r\n', '\n') !== rendered) {
  throw new Error('Refresh the handbook extract with node scripts/api-reference.mjs --write.');
}
