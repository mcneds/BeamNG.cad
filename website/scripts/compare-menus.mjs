// Run against the built handbook after exporting native controls into RUN/native.
import { createHash } from 'node:crypto';
import { readFile, readdir, writeFile, mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { panelEvidenceGroup } from './application-evidence.mjs';
import { chromium } from 'playwright';

const [run, seed, origin, pass, ...requested] = process.argv.slice(2);
if (!run || !/^\d+$/.test(seed) || !origin || !['before','after'].includes(pass)) {
  throw Error('Usage: node scripts/compare-menus.mjs RUN SEED PREVIEW_URL|--built before|after [--all|CONTROL_ID ...]');
}
const menus = JSON.parse(await readFile(new URL('../src/handbook/workspace-menus.json', import.meta.url)));
const families = [['Project'], ['Components'], ['Build','Verify'], ['Frame','Joints'], ['Materials','Delivery']];
const native = join(run, 'native');
const ids = (await readdir(native)).filter(f => f.endsWith('.png')).map(f => f.slice(0,-4));
const rank = id => createHash('sha256').update(seed + '/' + id).digest('hex');
const folder = join(run, pass);
await mkdir(folder, {recursive:true});
const measured = Object.keys(menus).filter(id => menus[id].panel.measure);
const all = requested.includes('--all');
const missing = measured.filter(id => !ids.includes(id));
if (all && missing.length) throw Error('Missing native panel captures: ' + missing.join(', '));
let preview, browser;
try {
  if (origin === '--built') {
    const { preview: serve } = await import('astro');
    preview = await serve({root: fileURLToPath(new URL('../', import.meta.url)), server: {host:'127.0.0.1', port:0}});
  }
  const baseURL = preview ? 'http://127.0.0.1:' + preview.port : origin;
  browser = await chromium.launch();
  const page = await browser.newPage({viewport:{width:1600,height:950},deviceScaleFactor:1});
  await page.goto(new URL('/reference/workspace-panels/', baseURL).href);
  await page.evaluate(() => document.fonts.ready);
  const cases = [];
  const sample = new Set(all ? measured : requested);
  for (const stages of families) {
    const pool = ids.filter(id => stages.includes(menus[id].stage.split(' · ')[0]));
    if (!pool.length) throw Error('No native capture in ' + stages);
    sample.add(pool.sort((a,b) => rank(a).localeCompare(rank(b)))[0]);
  }
  for (const id of sample) {
    if (!ids.includes(id)) throw Error('No native capture for ' + id);
    const png = await readFile(join(native, id + '.png'));
    const width = png.readUInt32BE(16);
    await page.goto(new URL('/reference/workspace-panels/#' + id, baseURL).href);
    const entry = page.locator('#' + id + ' > details.menu-context');
    if (!await entry.evaluate(el => el.open)) await entry.locator('summary').click();
    const figure = entry.locator('figure').filter({has:page.locator('[data-wf-id="' + id + '"]')});
    if (await figure.getAttribute('data-doc-evidence') !== panelEvidenceGroup(menus[id].stage) ||
        !await figure.getAttribute('data-reviewed')) throw Error('Missing workflow evidence on panel ' + id);
    const caption = await figure.locator('figcaption').innerText();
    if (caption !== menus[id].stage) throw Error('Mismatched menu for ' + id + ': ' + caption);
    const pane = figure.locator('.pane');
    await pane.evaluate((el,w) => Object.assign(el.style,{width:w+'px',maxWidth:'none'}),width);
    await pane.screenshot({path:join(folder,id+'.png'),animations:'disabled'});
    const bounds = await pane.boundingBox();
    const offsets = [];
    async function compare(node, x, y) {
      if (!node.measure) return;
      if (node.kind === 'button') {
        const rect = await figure.locator('[data-wf-id="' + node.id + '"]').boundingBox();
        offsets.push(Math.abs(rect.x-bounds.x-x), Math.abs(rect.y-bounds.y-y), Math.abs(rect.width-node.measure.width), Math.abs(rect.height-node.measure.height));
      }
      for (const child of node.children ?? []) {
        await compare(child, x+child.measure.left, y+child.measure.top);
      }
    }
    await compare(menus[id].panel, 0, 0);
    const maxButtonDelta = offsets.length ? Math.max(...offsets) : null;
    cases.push({id, stage:caption, maxButtonDelta, width, nativeHeight:png.readUInt32BE(20), handbookHeight:Math.round((await pane.boundingBox()).height)});
  }
  const overflow = [];
  const mobile = await browser.newPage({viewport:{width:390,height:844},deviceScaleFactor:1});
  for (const id of ids) {
    await mobile.goto(new URL('/reference/workspace-panels/#' + id, baseURL).href);
    const entry = mobile.locator('#' + id + ' > details.menu-context');
    if (!await entry.evaluate(el => el.open)) await entry.locator('summary').click();
    const clipped = await entry.locator('.pane').evaluate(el => {
      const bounds = el.getBoundingClientRect();
      return [...el.querySelectorAll('.wf-button,.wf-label,.wf-field')].filter(child => {
        const rect = child.getBoundingClientRect();
        return rect.left < bounds.left - 1 || rect.right > bounds.right + 1;
      }).map(child => child.textContent);
    });
    if (clipped.length) overflow.push({id,clipped});
  }
  await writeFile(join(folder,'sample.json'), JSON.stringify({seed,cases,narrow:{checked:ids.length,overflow}},null,2)+'\n');
  const shifted = cases.filter(row => row.maxButtonDelta !== null && row.maxButtonDelta > 1);
  if (pass === 'after' && shifted.length) {
    throw Error('Button bounds differ from WinForms by more than one CSS pixel: ' +
      shifted.map(row => row.id + ' (' + row.maxButtonDelta + ' px)').join(', '));
  }
  const resized = cases.filter(row => Math.abs(row.nativeHeight - row.handbookHeight) > 1);
  if (pass === 'after' && resized.length) {
    throw Error('Panel heights differ from WinForms by more than one CSS pixel: ' +
      resized.map(row => row.id + ' (' + row.nativeHeight + ' vs ' + row.handbookHeight + ' px)').join(', '));
  }
  if (pass === 'after' && overflow.length) throw Error('Narrow panels overflow: ' + JSON.stringify(overflow));
  console.table(cases);
} finally {
  try { await browser?.close(); } finally { await preview?.stop(); }
}
