import assert from 'node:assert/strict';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { checkRepositoryDocuments } from './check-repository-docs.mjs';

test('repository guide links use Markdown parsing, including reference links and images', async t => {
  const root = await mkdtemp(join(tmpdir(), 'beamng-docs-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  await mkdir(join(root, 'folder'));
  await writeFile(join(root, 'folder', 'page.md'), '# Target\n\n## Repeated\n\n## Repeated\n');
  await writeFile(join(root, 'image.svg'), '<svg/>');
  await writeFile(join(root, 'README.md'), [
    '# Guide', '[Reference][page]', '[Duplicate heading](folder/page.md#repeated-1)',
    '![Figure](image.svg)', '[External](https://example.invalid/)',
    '[page]: folder/page.md#target', '```md', '[Example](missing-example.md)', '```',
  ].join('\n'));
  assert.deepEqual(await checkRepositoryDocuments(root, ['README.md']), []);
});

test('broken files, anchors, images and repository escapes fail content verification', async t => {
  const root = await mkdtemp(join(tmpdir(), 'beamng-docs-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  await writeFile(join(root, 'README.md'), [
    '# Guide', '[Missing](missing.md)', '[Anchor](#absent)',
    '![Missing image](missing.png)', '[Outside](../outside.md)',
  ].join('\n'));
  const errors = await checkRepositoryDocuments(root, ['README.md']);
  assert.equal(errors.length, 4);
  for (const fragment of ['missing.md', 'missing anchor #absent', 'missing.png', 'escapes repository']) {
    assert.ok(errors.some(error => error.includes(fragment)), fragment);
  }
});
