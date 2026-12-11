import { createHash, randomUUID } from 'node:crypto';
import { execFileSync, spawnSync } from 'node:child_process';
import { appendFileSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, isAbsolute, relative, resolve, sep } from 'node:path';

export const repository = 'https://github.com/mcneds/BeamNG.cad';
export const pagesProject = 'beamng-cad-docs';
export const manifestName = 'preview-build.json';
const commands = ['npm run check', 'npm run build'];

export function fullCommit(value, label) {
  if (!/^[0-9a-f]{40}$/.test(value ?? '')) throw new Error(`${label} must be a full lowercase 40-character Git commit SHA.`);
  return value;
}

export function run(command, args, options = {}) {
  const result = spawnSync(command, args, { stdio: 'inherit', ...options });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`${command} failed (${result.status ?? result.signal}).`);
}

export function runNpm(script, options = {}) {
  if (!commands.includes(`npm run ${script}`)) throw new Error('Unsupported preview build command.');
  if (process.env.npm_execpath) run(process.execPath, [process.env.npm_execpath, 'run', script], options);
  else run('npm', ['run', script], { ...options, shell: process.platform === 'win32' });
}

function git(root, args) {
  return execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
}

export function checkoutIdentity(root, { head, base, pr, allowMerge = false } = {}) {
  if (resolve(git(root, ['rev-parse', '--show-toplevel'])) !== resolve(root)) throw new Error('Build from a complete repository checkout.');
  for (const required of ['beamng.cad/FramePipeline', 'dependencies/cad-calibration', 'tools', 'website/package-lock.json']) {
    if (!existsSync(resolve(root, required))) throw new Error(`Full repository input is missing: ${required}`);
  }
  if (git(root, ['status', '--porcelain', '--untracked-files=normal'])) throw new Error('Commit or remove source changes before creating a revision-bound preview.');
  const missing = git(root, ['ls-files', '-z']).split('\0').filter(path => path && !existsSync(resolve(root, path)));
  if (missing.length) throw new Error(`Full repository input is missing: ${missing[0]}`);
  if (git(root, ['ls-files', '-v', '-z']).split('\0').some(entry => entry && !entry.startsWith('H '))) throw new Error('Preview checkout cannot hide source changes with sparse or assume-unchanged index flags.');
  const checkoutCommit = fullCommit(git(root, ['rev-parse', 'HEAD']), 'Checkout');
  const headCommit = fullCommit(head || checkoutCommit, 'Head');
  const baseCommit = base ? fullCommit(base, 'Base') : null;
  const pullRequest = pr === undefined || pr === '' ? null : Number(pr);
  if (pullRequest !== null && (!/^[1-9]\d*$/.test(String(pr)) || !Number.isSafeInteger(pullRequest))) throw new Error('PR must be a positive integer.');
  if (pullRequest && (!head || !base)) throw new Error('PR previews require explicit full head and base commits.');
  for (const commit of [headCommit, baseCommit].filter(Boolean)) git(root, ['cat-file', '-e', `${commit}^{commit}`]);
  let checkoutKind = 'exact-head';
  if (checkoutCommit !== headCommit) {
    const parents = git(root, ['show', '-s', '--format=%P', 'HEAD']).split(' ');
    if (!allowMerge || !pullRequest || !baseCommit || parents.length !== 2 || !parents.includes(headCommit) || !parents.includes(baseCommit)) {
      throw new Error('Checkout is not the requested head. Only an explicit PR merge checkout with the recorded base and head parents is accepted.');
    }
    checkoutKind = 'pr-merge';
  }
  return { repository, pullRequest, headCommit, baseCommit, checkoutCommit, checkoutKind };
}

function safePath(path) {
  if (!path || path.split('/').some(part => !part || part === '..' || part.startsWith('.')) || /[\\\r\n]/.test(path)) throw new Error(`Unsafe preview artifact path: ${path}`);
  if (/(?:\.log|\.cs|\.py|\.ps1|\.zip|\.tar(?:\.gz)?|\.tgz|\.7z|\.rar|\.sldprt|\.sldasm|\.slddrw|\.step|\.stp|\.iges|\.igs|\.beamng-project\.json)$/i.test(path) || /(^|\/)(?:_worker\.js|_routes\.json|functions)(\/|$)/i.test(path)) {
    throw new Error(`Unexpected published artifact: ${path}`);
  }
}

export function inventory(dist) {
  if (!lstatSync(dist).isDirectory() || lstatSync(dist).isSymbolicLink()) throw new Error('Preview output must be a regular directory.');
  const files = [];
  function walk(dir) {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const file = resolve(dir, entry.name);
      const path = relative(dist, file).split(sep).join('/');
      safePath(path);
      if (entry.isDirectory()) walk(file);
      else if (!entry.isFile()) throw new Error(`Preview artifacts must contain regular files, not links: ${path}`);
      else if (path !== manifestName) {
        const bytes = readFileSync(file);
        files.push({ path, bytes: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') });
      }
    }
  }
  walk(dist);
  files.sort((a, b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
  for (const path of ['index.html', 'pagefind/pagefind.js', 'pagefind/pagefind-entry.json']) {
    if (!files.some(file => file.path === path && file.bytes > 0)) throw new Error(`Incomplete handbook output: missing ${path}`);
  }
  return files;
}

function validateIdentity(data) {
  if (data.repository !== repository) throw new Error('Preview repository does not match this handbook.');
  fullCommit(data.checkoutCommit, 'Checkout');
  fullCommit(data.headCommit, 'Head');
  if (data.baseCommit !== null) fullCommit(data.baseCommit, 'Base');
  if (data.pullRequest !== null && (!Number.isSafeInteger(data.pullRequest) || data.pullRequest < 1 || !data.baseCommit)) throw new Error('Invalid PR preview identity.');
  if (!['exact-head', 'pr-merge'].includes(data.checkoutKind) || (data.checkoutKind === 'exact-head') !== (data.checkoutCommit === data.headCommit)) throw new Error('Invalid preview checkout kind.');
  if (data.checkoutKind === 'pr-merge' && (!data.pullRequest || !data.baseCommit)) throw new Error('Merge previews require a PR and base.');
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

export function stampPreview(dist, identity, { builtAt = new Date().toISOString(), runUrl = null, nodeVersion = process.version } = {}) {
  validateIdentity(identity);
  for (const path of [manifestName, 'preview-build']) {
    if (lstatSync(resolve(dist, path), { throwIfNoEntry: false })) throw new Error(`Refusing to overwrite existing preview identity: ${path}`);
  }
  if (runUrl && !/^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/actions\/runs\/\d+(?:\/attempts\/\d+)?$/.test(runUrl)) throw new Error('Invalid GitHub Actions run URL.');
  const data = { schemaVersion: 1, ...identity, builtAt, nodeVersion, commands, runUrl };
  const rows = [
    ['PR', identity.pullRequest ?? 'Local branch'], ['Actual checkout', identity.checkoutCommit],
    ['Checkout kind', identity.checkoutKind], ['PR head', identity.headCommit],
    ['PR base', identity.baseCommit ?? 'Not supplied'], ['Built at (UTC)', builtAt], ['Node', nodeVersion],
  ].map(([label, value]) => `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`).join('\n');
  mkdirSync(resolve(dist, 'preview-build'));
  writeFileSync(resolve(dist, 'preview-build/index.html'), `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="robots" content="noindex"><title>Handbook preview build</title>
<style>body{font:1rem/1.6 system-ui,sans-serif;max-width:60rem;margin:3rem auto;padding:0 1rem}dd{margin:0 0 1rem;overflow-wrap:anywhere}dt{font-weight:bold}a{overflow-wrap:anywhere}</style></head>
<body><main><h1>Handbook preview build</h1><p>This complete static handbook was built from the checkout below. A PR merge checkout differs from the submitted PR head.</p><dl>${rows}</dl>
<p>Build commands: <code>npm run check</code>, <code>npm run build</code>.</p>
<p><a href="/">Open the handbook</a> · <a href="/preview-build.json">Build identity and file hashes</a> · <a href="${repository}/commit/${identity.checkoutCommit}">Source commit</a>${runUrl ? ` · <a href="${runUrl}">CI run</a>` : ''}</p></main></body></html>\n`);
  data.files = inventory(dist);
  writeFileSync(resolve(dist, manifestName), `${JSON.stringify(data, null, 2)}\n`);
  return data;
}

export function verifyPreview(dist, expectedCommit) {
  if (!lstatSync(resolve(dist, manifestName)).isFile() || lstatSync(resolve(dist, manifestName)).isSymbolicLink()) throw new Error('Preview manifest must be a regular file.');
  const data = JSON.parse(readFileSync(resolve(dist, manifestName), 'utf8'));
  if (data.schemaVersion !== 1) throw new Error('Unsupported preview manifest version.');
  const keys = ['schemaVersion', 'repository', 'pullRequest', 'headCommit', 'baseCommit', 'checkoutCommit', 'checkoutKind', 'builtAt', 'nodeVersion', 'commands', 'runUrl', 'files'];
  if (Object.keys(data).sort().join() !== keys.sort().join()) throw new Error('Unexpected preview metadata fields.');
  validateIdentity(data);
  if (expectedCommit && data.checkoutCommit !== fullCommit(expectedCommit, 'Expected commit')) throw new Error('Preview was built from a different checkout commit.');
  if (JSON.stringify(data.commands) !== JSON.stringify(commands) || !Number.isFinite(Date.parse(data.builtAt)) || !/^v\d+\.\d+\.\d+$/.test(data.nodeVersion)) throw new Error('Invalid preview build provenance.');
  if (JSON.stringify(data.files) !== JSON.stringify(inventory(dist))) throw new Error('Preview files differ from the build manifest; rebuild before distributing.');
  return data;
}

export function archivePreview(dist, destination) {
  const archive = resolve(destination);
  const fromDist = relative(resolve(dist), archive);
  if (!fromDist || (!fromDist.startsWith(`..${sep}`) && fromDist !== '..' && !isAbsolute(fromDist))) throw new Error('Write the preview archive outside dist.');
  if (lstatSync(archive, { throwIfNoEntry: false })) throw new Error('Refusing to overwrite an existing preview archive.');
  verifyPreview(dist);
  mkdirSync(dirname(archive), { recursive: true });
  const temporary = `${archive}.${randomUUID()}.tmp`;
  try {
    run('tar', ['-czf', temporary, '-C', resolve(dist), '.']);
    copyFileSync(temporary, archive, constants.COPYFILE_EXCL);
  } finally { rmSync(temporary, { force: true }); }
  return archive;
}

export function writeActionsMetadata(identity, env = process.env) {
  validateIdentity(identity);
  const artifact = `handbook-${identity.pullRequest ? `pr-${identity.pullRequest}` : 'branch'}-${identity.checkoutCommit}`;
  if (env.GITHUB_OUTPUT) appendFileSync(env.GITHUB_OUTPUT, [
    `commit=${identity.checkoutCommit}`, `artifact=${artifact}`, '',
  ].join('\n'));
  if (env.GITHUB_STEP_SUMMARY) appendFileSync(env.GITHUB_STEP_SUMMARY, [
    '### Handbook preview', '',
    `- Actual checkout: \`${identity.checkoutCommit}\` (${identity.checkoutKind})`,
    `- PR head: \`${identity.headCommit}\``,
    `- PR base: \`${identity.baseCommit ?? 'not supplied'}\``,
    `- Artifact: \`${artifact}\` (complete dist; no repository archive)`, '',
    'Download the artifact, extract it, and run `python -m http.server 4321 --bind 127.0.0.1 --directory <extracted-directory>`. Open http://127.0.0.1:4321/ and /preview-build/.', '',
  ].join('\n'));
  return artifact;
}

export function previewTarget(data, commit, branch, project = pagesProject) {
  fullCommit(commit, 'Deployment commit');
  if (data.checkoutCommit !== commit) throw new Error('Deployment commit differs from the built checkout.');
  if (!data.pullRequest) throw new Error('A Pages PR preview requires a recorded PR number.');
  const expectedBranch = `pr-${data.pullRequest}-${commit}`;
  if (branch !== expectedBranch) throw new Error(`Preview branch must be ${expectedBranch}. Production branches are not accepted.`);
  if (project !== pagesProject) throw new Error(`Preview upload is limited to the existing ${pagesProject} project.`);
  return { project, branch, commit };
}

export function validatePagesProject(data, target) {
  if (!data?.success || data.result?.name !== target.project) throw new Error('The existing Pages project could not be verified. No upload was started.');
  if (data.result.production_branch !== 'main' || data.result.production_branch === target.branch) throw new Error('Unexpected Pages production branch. No upload was started.');
}
