/** Check the repository guides registered for prose verification, using Astro's Markdown parser. */
import { execFileSync } from 'node:child_process';
import { readFile, stat } from 'node:fs/promises';
import { dirname, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import { load } from 'cheerio';

export async function checkRepositoryDocuments(root, sources) {
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false });
  const rendered = new Map();
  const errors = [];
  async function document(file) {
    if (!rendered.has(file)) {
      const result = await renderer.render(await readFile(file, 'utf8'));
      rendered.set(file, load(result.code));
    }
    return rendered.get(file);
  }
  for (const source of sources) {
    const file = resolve(root, source);
    const $ = await document(file);
    const links = $('a[href], img[src]').toArray().map(element => $(element).attr('href') ?? $(element).attr('src'));
    for (const raw of links) {
      if (!raw || /^(?:[a-z][a-z\d+.-]*:|\/\/)/i.test(raw)) continue;
      const url = new URL(raw, pathToFileURL(file));
      const target = fileURLToPath(url);
      if (target !== root && !target.startsWith(root + sep)) {
        errors.push(`${source}: link escapes repository: ${raw}`);
        continue;
      }
      try { await stat(target); }
      catch { errors.push(`${source}: missing ${raw}`); continue; }
      if (url.hash && /\.mdx?$/.test(target)) {
        const page = await document(target);
        const id = decodeURIComponent(url.hash.slice(1));
        if (!page('[id]').toArray().some(element => page(element).attr('id') === id)) {
          errors.push(`${source}: missing anchor ${raw}`);
        }
      }
    }
  }
  return errors;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
  const map = JSON.parse(await readFile(resolve(root, 'project-map.json'), 'utf8'));
  const tracked = new Set(execFileSync('git', ['ls-files', '-z'], { cwd: root, encoding: 'utf8' }).split('\0'));
  // Directory-profile handbook pages are checked after rendering by check-links.mjs.
  const sources = map.rules.filter(rule => rule.path.endsWith('.md')
    && rule.verificationProfiles?.includes('prose') && tracked.has(rule.path)).map(rule => rule.path);
  const errors = await checkRepositoryDocuments(root, sources);
  if (errors.length) { console.error(errors.join('\n')); process.exitCode = 1; }
  else console.log(`Checked ${sources.length} repository guides: relative links, anchors and images passed.`);
}
