import { execFileSync } from 'node:child_process';
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

// Keep implementation links on the revision used to build this handbook.
// Explicit historical commit links remain unchanged.
let revision = process.env.HANDBOOK_PREVIEW_COMMIT;
if (!revision) {
  try { revision = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); }
  catch { revision = 'main'; } // Supported website-only source export.
}
if (revision !== 'main' && !/^[0-9a-f]{40}$/.test(revision)) throw new Error('Invalid handbook source commit');

async function stamp(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isDirectory()) await stamp(path);
    else if (entry.name.endsWith('.html')) {
      const source = await readFile(path, 'utf8');
      const result = source.replace(
        /(href=["']https:\/\/github\.com\/mcneds\/BeamNG\.cad\/(?:blob|tree)\/)main\//g,
        '$1' + revision + '/',
      );
      if (result !== source) await writeFile(path, result);
    }
  }
}
await stamp(resolve('dist'));
console.log('Handbook source links identify ' + revision + '.');
