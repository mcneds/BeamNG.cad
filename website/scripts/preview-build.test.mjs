import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { archivePreview, checkoutIdentity, inventory, pagesProject, previewTarget, stampPreview, validatePagesProject, verifyPreview, writeActionsMetadata } from './preview-artifact.mjs';

const deployScript = fileURLToPath(new URL('./deploy-preview.mjs', import.meta.url));

function fixture(t) {
  const root = mkdtempSync(resolve(tmpdir(), 'handbook-preview-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const write = (name, value) => {
    mkdirSync(dirname(resolve(root, name)), { recursive: true });
    writeFileSync(resolve(root, name), value);
  };
  const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
  git('init', '-b', 'main');
  git('config', 'user.email', 'preview-test@example.invalid');
  git('config', 'user.name', 'Handbook preview test');
  write('.gitignore', 'website/dist/\nartifacts/\n');
  write('beamng.cad/FramePipeline/example.py', 'source only\n');
  write('dependencies/cad-calibration/example.txt', 'source only\n');
  write('tools/example.txt', 'source only\n');
  write('website/package-lock.json', '{}\n');
  git('add', '.');
  git('commit', '-qm', 'Fixture base');
  const base = git('rev-parse', 'HEAD');
  git('switch', '-c', 'topic');
  write('website/page.md', 'Reviewed page\n');
  git('add', '.');
  git('commit', '-qm', 'Fixture head');
  const head = git('rev-parse', 'HEAD');
  const dist = resolve(root, 'website/dist');
  const content = {
    'index.html': '<!doctype html><title>Handbook</title><a href="/nested/">Nested page</a>',
    'nested/index.html': '<!doctype html><title>Nested page</title>',
    '_astro/site.css': 'body { color: black; }',
    '_astro/site.js': 'document.documentElement.dataset.ready = "true";',
    '_astro/math.woff2': Buffer.from([0, 1, 2, 255]),
    'assets/example.json': '{"selected":"reviewed data"}',
    'pagefind/pagefind.js': 'export const search = () => [];',
    'pagefind/pagefind-entry.json': '{"languages":{"en":{"hash":"fixture","page_count":2}}}',
  };
  for (const [name, value] of Object.entries(content)) write(`website/dist/${name}`, value);
  const identity = checkoutIdentity(root, { pr: '107', head, base });
  const stamp = () => stampPreview(dist, identity, { builtAt: '2026-12-08T12:00:00.000Z', nodeVersion: 'v24.22.3' });
  return { root, write, git, head, base, dist, identity, stamp, content };
}

test('records the actual clean checkout separately from PR head and base', t => {
  const f = fixture(t);
  assert.equal(f.identity.checkoutCommit, f.head);
  assert.equal(f.identity.baseCommit, f.base);
  assert.equal(f.identity.checkoutKind, 'exact-head');
  assert.throws(() => checkoutIdentity(f.root, { head: f.head.slice(0, 12) }), /full lowercase/);
  assert.throws(() => checkoutIdentity(f.root, { pr: '107', head: f.head }), /explicit full head and base/);
  assert.throws(() => checkoutIdentity(f.root, { pr: '107.5', head: f.head, base: f.base }), /positive integer/);
});

test('dirty tracked and untracked source cannot be attributed to a commit', t => {
  const f = fixture(t);
  f.write('website/page.md', 'Uncommitted change\n');
  assert.throws(() => checkoutIdentity(f.root), /source changes/);
  f.git('restore', 'website/page.md');
  f.write('website/untracked.md', 'Untracked change\n');
  assert.throws(() => checkoutIdentity(f.root), /source changes/);
});

test('a sparse or website-only checkout cannot masquerade as full-source verification', t => {
  const f = fixture(t);
  f.git('update-index', '--skip-worktree', 'tools/example.txt');
  rmSync(resolve(f.root, 'tools/example.txt'));
  assert.throws(() => checkoutIdentity(f.root), /Full repository input is missing: tools\/example.txt/);
});

test('index flags cannot hide a modified tracked source from preview provenance', t => {
  const f = fixture(t);
  f.git('update-index', '--assume-unchanged', 'website/page.md');
  f.write('website/page.md', 'Hidden local edit\n');
  assert.equal(f.git('status', '--porcelain'), '');
  assert.throws(() => checkoutIdentity(f.root), /assume-unchanged index flags/);
});

test('CI merge identity requires exact parents and writes separate Actions output lines for its actual checkout', t => {
  const f = fixture(t);
  f.git('switch', 'main');
  f.write('base-change.txt', 'New base\n');
  f.git('add', '.');
  f.git('commit', '-qm', 'Advance base');
  const base = f.git('rev-parse', 'HEAD');
  f.git('merge', '--no-ff', 'topic', '-m', 'Synthetic PR merge');
  assert.throws(() => checkoutIdentity(f.root, { pr: '107', head: f.head, base }), /not the requested head/);
  const merged = checkoutIdentity(f.root, { pr: '107', head: f.head, base, allowMerge: true });
  assert.equal(merged.checkoutKind, 'pr-merge');
  assert.equal(merged.checkoutCommit, f.git('rev-parse', 'HEAD'));
  assert.notEqual(merged.checkoutCommit, merged.headCommit);
  assert.throws(() => checkoutIdentity(f.root, { pr: '107', head: f.head, base: f.base, allowMerge: true }), /recorded base and head parents/);
  mkdirSync(resolve(f.root, 'artifacts'));
  const output = resolve(f.root, 'artifacts/github-output');
  const summary = resolve(f.root, 'artifacts/github-summary');
  const artifact = writeActionsMetadata(merged, { GITHUB_OUTPUT: output, GITHUB_STEP_SUMMARY: summary });
  assert.deepEqual(readFileSync(output, 'utf8').split('\n'), [
    `commit=${merged.checkoutCommit}`, `artifact=handbook-pr-107-${merged.checkoutCommit}`, '',
  ]);
  const lines = readFileSync(summary, 'utf8').split('\n');
  assert.equal(lines[0], '### Handbook preview');
  assert.ok(lines.includes(`- Actual checkout: \`${merged.checkoutCommit}\` (pr-merge)`));
  assert.ok(lines.includes(`- PR head: \`${f.head}\``));
  assert.ok(lines.includes(`- Artifact: \`${artifact}\` (complete dist; no repository archive)`));
  assert.equal(lines.at(-1), '');
});

test('complete archive preserves nested pages, fonts, scripts, CSS, data and search byte-for-byte', t => {
  const f = fixture(t);
  f.stamp();
  const archive = resolve(f.root, 'artifacts/full-preview.tar.gz');
  archivePreview(f.dist, archive);
  const extracted = resolve(f.root, 'artifacts/extracted');
  mkdirSync(extracted);
  execFileSync('tar', ['-xzf', archive, '-C', extracted]);
  const data = verifyPreview(extracted, f.head);
  assert.equal(data.files.length, Object.keys(f.content).length + 1);
  for (const [name, content] of Object.entries(f.content)) assert.deepEqual(readFileSync(resolve(extracted, name)), Buffer.from(content));
  assert.ok(data.files.some(file => file.path === 'preview-build/index.html'));
  assert.ok(data.files.every(file => !file.path.startsWith('beamng.cad/') && !file.path.startsWith('tools/')));
  assert.throws(() => archivePreview(f.dist, archive), /overwrite/);
  assert.throws(() => archivePreview(f.dist, resolve(f.dist, 'archive.tar.gz')), /outside dist/);
});

test('changed, removed and extra build assets invalidate the manifest', t => {
  const f = fixture(t);
  f.stamp();
  assert.throws(() => verifyPreview(f.dist, f.base), /different checkout/);
  f.write('website/dist/_astro/math.woff2', 'different font');
  assert.throws(() => verifyPreview(f.dist), /differ from the build manifest/);
  f.write('website/dist/_astro/math.woff2', f.content['_astro/math.woff2']);
  rmSync(resolve(f.dist, 'nested/index.html'));
  assert.throws(() => verifyPreview(f.dist), /differ from the build manifest/);
  f.write('website/dist/nested/index.html', f.content['nested/index.html']);
  f.write('website/dist/extra.html', 'Extra page');
  assert.throws(() => verifyPreview(f.dist), /differ from the build manifest/);
});

test('missing search, private files and Pages server code are refused', t => {
  const f = fixture(t);
  for (const name of ['.env', '.git/config', 'private.sldasm', 'session.log', 'source.zip', 'sessions.tar.gz', '_worker.js', 'functions/upload.js']) {
    f.write(`website/dist/${name}`, 'Not a public asset');
    assert.throws(() => inventory(f.dist), /Unsafe preview artifact|Unexpected published artifact/);
    rmSync(resolve(f.dist, name), { force: true });
    if (name.includes('/')) rmSync(dirname(resolve(f.dist, name)), { recursive: true, force: true });
  }
  rmSync(resolve(f.dist, 'pagefind/pagefind.js'));
  assert.throws(() => inventory(f.dist), /missing pagefind\/pagefind.js/);
});

test('artifact symlinks cannot include files outside the built website', { skip: process.platform === 'win32' }, t => {
  const f = fixture(t);
  symlinkSync(resolve(f.root, 'website/page.md'), resolve(f.dist, 'linked.html'));
  assert.throws(() => inventory(f.dist), /regular files, not links/);
});

test('preview metadata contains only the bounded build identity and cannot be overwritten', t => {
  const f = fixture(t);
  f.stamp();
  assert.throws(() => f.stamp(), /overwrite existing preview identity/);
  const manifest = JSON.parse(readFileSync(resolve(f.dist, 'preview-build.json'), 'utf8'));
  manifest.environment = { unrelated: 'must not be distributed' };
  f.write('website/dist/preview-build.json', JSON.stringify(manifest));
  assert.throws(() => verifyPreview(f.dist), /Unexpected preview metadata fields/);
});

test('preview deployment requires the full built commit and an explicit PR-specific branch', t => {
  const f = fixture(t);
  const branch = `pr-107-${f.head}`;
  assert.deepEqual(previewTarget(f.identity, f.head, branch), { project: pagesProject, branch, commit: f.head });
  for (const name of [undefined, '', 'main', 'master', 'production', `pr-108-${f.head}`, `pr-107-${f.head.slice(0, 12)}`]) {
    assert.throws(() => previewTarget(f.identity, f.head, name), /Preview branch must be/);
  }
  assert.throws(() => previewTarget(f.identity, f.base, branch), /differs from the built checkout/);
  assert.throws(() => previewTarget(f.identity, f.head.slice(0, 12), branch), /full lowercase/);
  assert.throws(() => previewTarget(f.identity, f.head, branch, 'new-project'), /existing/);
});

test('remote project refusal prevents missing, renamed or production-targeted uploads', t => {
  const f = fixture(t);
  const target = previewTarget(f.identity, f.head, `pr-107-${f.head}`);
  validatePagesProject({ success: true, result: { name: pagesProject, production_branch: 'main' } }, target);
  for (const response of [null, { success: false }, { success: true, result: { name: 'other', production_branch: 'main' } }]) {
    assert.throws(() => validatePagesProject(response, target), /could not be verified/);
  }
  for (const production of [undefined, '', 'master', target.branch]) {
    assert.throws(() => validatePagesProject({ success: true, result: { name: pagesProject, production_branch: production } }, target), /Unexpected Pages production branch/);
  }
});

test('the preview CLI verifies a complete artifact without credentials and rejects production', t => {
  const f = fixture(t);
  f.stamp();
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^(?:CLOUDFLARE_|CF_|WRANGLER_)/.test(name)));
  const args = [deployScript, `--dist=${f.dist}`, `--commit=${f.head}`, '--dry-run'];
  const preview = spawnSync(process.execPath, [...args, `--branch=pr-107-${f.head}`], { env, encoding: 'utf8' });
  assert.equal(preview.status, 0, preview.stderr);
  assert.match(preview.stdout, /No Cloudflare request made/);
  const production = spawnSync(process.execPath, [...args, '--branch=main'], { env, encoding: 'utf8' });
  assert.equal(production.status, 1);
  assert.match(production.stderr, /Production branches are not accepted/);
});
