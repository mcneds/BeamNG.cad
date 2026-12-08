import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { archivePreview, checkoutIdentity, run, runNpm, stampPreview, verifyPreview, writeActionsMetadata } from './preview-artifact.mjs';

const site = fileURLToPath(new URL('../', import.meta.url));
try {
  const { values } = parseArgs({ options: {
    head: { type: 'string' }, base: { type: 'string' }, pr: { type: 'string' },
    archive: { type: 'string' }, 'allow-merge-checkout': { type: 'boolean', default: false },
  } });
  const root = resolve(site, '..');
  const selection = {
    head: values.head ?? process.env.PREVIEW_HEAD_SHA,
    base: values.base ?? process.env.PREVIEW_BASE_SHA,
    pr: values.pr ?? process.env.PREVIEW_PR_NUMBER,
    allowMerge: values['allow-merge-checkout'],
  };
  const identity = checkoutIdentity(root, selection);
  // An unconfigured local .env must not silently give this review artifact production metadata.
  const env = { ...process.env, SITE_URL: process.env.SITE_URL ?? '', HANDBOOK_PREVIEW_BUILD: '1', HANDBOOK_PREVIEW_COMMIT: identity.checkoutCommit };
  runNpm('check', { cwd: site, env });
  runNpm('build', { cwd: site, env });
  if (JSON.stringify(checkoutIdentity(root, selection)) !== JSON.stringify(identity)) throw new Error('Checkout changed during the preview build.');
  const runUrl = process.env.GITHUB_ACTIONS === 'true' ? `https://github.com/${process.env.GITHUB_REPOSITORY}/actions/runs/${process.env.GITHUB_RUN_ID}/attempts/${process.env.GITHUB_RUN_ATTEMPT}` : null;
  const dist = resolve(site, 'dist');
  stampPreview(dist, identity, { runUrl });
  run(process.execPath, [resolve(site, 'scripts/check-links.mjs')], { cwd: site, env });
  const data = verifyPreview(dist, identity.checkoutCommit);
  if (values.archive) console.log(`Complete site archive: ${archivePreview(dist, resolve(process.cwd(), values.archive))}`);
  writeActionsMetadata(identity);
  console.log(`Verified ${data.files.length} preview files at ${identity.checkoutCommit} (${identity.checkoutKind}).`);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
