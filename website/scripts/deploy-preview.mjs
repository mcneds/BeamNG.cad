import { cpSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { pagesProject, previewTarget, run, validatePagesProject, verifyPreview } from './preview-artifact.mjs';

const site = fileURLToPath(new URL('../', import.meta.url));
try {
  const { values } = parseArgs({ options: {
    commit: { type: 'string' }, branch: { type: 'string' }, dist: { type: 'string' },
    'dry-run': { type: 'boolean', default: false },
  } });
  const dist = values.dist ? resolve(values.dist) : resolve(site, 'dist');
  const data = verifyPreview(dist, values.commit);
  const target = previewTarget(data, values.commit, values.branch, process.env.CLOUDFLARE_PAGES_PROJECT ?? pagesProject);
  if (values['dry-run']) {
    console.log(`Verified complete preview for ${target.project}, branch ${target.branch}, commit ${target.commit}. No Cloudflare request made; live project validation is required before upload.`);
  } else {
    const account = process.env.CLOUDFLARE_ACCOUNT_ID;
    const token = process.env.CLOUDFLARE_API_TOKEN;
    if (!/^[0-9a-f]{32}$/i.test(account ?? '') || !token) throw new Error('Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN for the existing Pages project before preview upload.');
    const response = await fetch(`https://api.cloudflare.com/client/v4/accounts/${account}/pages/projects/${pagesProject}`, {
      headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(15000), redirect: 'error',
    });
    if (!response.ok) throw new Error(`Existing Pages project lookup failed (HTTP ${response.status}). No upload was started.`);
    validatePagesProject(await response.json(), target);
    const staging = mkdtempSync(resolve(tmpdir(), 'beamng-handbook-preview-'));
    try {
      // Only verified dist files are available to Wrangler: no repo config, Functions, .env or sources.
      const upload = resolve(staging, 'dist');
      cpSync(dist, upload, { recursive: true, dereference: false, errorOnExist: true, force: false });
      verifyPreview(upload, target.commit);
      const metadata = JSON.parse(readFileSync(resolve(site, 'node_modules/wrangler/package.json'), 'utf8'));
      const wrangler = resolve(site, 'node_modules/wrangler', typeof metadata.bin === 'string' ? metadata.bin : metadata.bin.wrangler);
      const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^(?:CLOUDFLARE_|CF_|WRANGLER_)/.test(name)));
      Object.assign(env, { CLOUDFLARE_ACCOUNT_ID: account, CLOUDFLARE_API_TOKEN: token, CI: 'true', WRANGLER_SEND_METRICS: 'false' });
      run(process.execPath, [wrangler, 'pages', 'deploy', upload, '--project-name', target.project,
        '--branch', target.branch, '--commit-hash', target.commit, '--commit-dirty=false',
        '--commit-message', `Handbook PR ${data.pullRequest} (${data.checkoutKind})`, '--force'],
      { cwd: staging, env, stdio: ['ignore', 'inherit', 'inherit'] });
    } finally { rmSync(staging, { recursive: true, force: true }); }
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
