import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {runInNewContext} from 'node:vm';

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = new Map();
    this.dataset = {};
    this.events = new Map();
    this.value = '';
    this.text = '';
  }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return this.text + this.children.map(node => node.textContent ?? node).join(''); }
  get options() { return this.children; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.text = ''; this.children = nodes; }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  addEventListener(name, callback) { this.events.set(name, callback); }
  querySelectorAll(selector) {
    return descendants(this).filter(node => selector === 'details[open]' && node.tagName === 'DETAILS' && node.open);
  }
  scrollIntoView() { this.scrolled = true; }
}
function descendants(node) {
  return node.children.flatMap(child => child instanceof Element ? [child, ...descendants(child)] : []);
}

let sequence = 0;
async function browser(fragment, hash = '') {
  const html = fragment ? await readFile(new URL('./public/' + fragment, import.meta.url), 'utf8') : '';
  const fields = new Map([...html.matchAll(/<([a-z0-9-]+)\b[^>]*\bid="([^"]+)"[^>]*>/g)].map(([, tag, id]) => {
    const node = new Element(tag); node.id = id; return [id, node];
  }));
  for (const [, id, body] of html.matchAll(/<select id="([^"]+)"[^>]*>([\s\S]*?)<\/select>/g)) {
    const select = fields.get(id);
    for (const [, value, caption] of body.matchAll(/<option value="([^"]+)"[^>]*>([^<]*)<\/option>/g)) {
      const option = new Element('option'); option.value = value; option.textContent = caption; select.append(option);
    }
    select.value = select.options[0]?.value || '';
  }
  const timers = [], requests = [], redirects = [];
  const document = {
    createElement: tag => new Element(tag),
    getElementById: id => fields.get(id) || [...fields.values()].flatMap(descendants).find(node => node.id === id),
    querySelector: () => null,
    addEventListener() {},
  };
  let reply = {status:200, body:null};
  const globals = {
    document,
    window:{addEventListener() {}},
    location:{hash, pathname:"/campaigns/", replace:path => redirects.push(path)},
    fetch:async (path, options) => {
      requests.push({path, options});
      return {status:reply.status, ok:reply.status >= 200 && reply.status < 300, json:async () => structuredClone(reply.body)};
    },
    setTimeout:(callback, delay) => { timers.push({callback, delay}); return timers.length; },
  };
  const saved = new Map(Object.keys(globals).map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  for (const [key, value] of Object.entries(globals)) Object.defineProperty(globalThis, key, {value, configurable:true, writable:true});
  return {
    fields, timers, requests, redirects,
    reply(body, status = 200) { reply = {body, status}; },
    async load(script) {
      if (script === 'directory.js') {
        runInNewContext(await readFile(new URL('./public/' + script, import.meta.url), 'utf8'), globals, {filename:script});
        return;
      }
      const loaded = await import(new URL('./public/' + script + '?test=' + sequence++, import.meta.url));
      await new Promise(setImmediate);
      return loaded;
    },
    async refresh() {
      const timer = timers.shift(); assert.equal(timer.delay, 30000); await timer.callback();
    },
    restore() {
      for (const [key, descriptor] of saved) {
        if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
      }
    },
  };
}

test('shared progress renders plain text and only a valid measured fraction', async () => {
  const page = await browser();
  try {
    const {countedProgress} = await page.load('report-ui.js');
    const measured = countedProgress('<img src=x> checked', 2, 4);
    assert.equal(measured.children[0].textContent, '<img src=x> checked · 2 of 4');
    const bar = measured.children[1];
    assert.equal(bar.tagName, 'PROGRESS');
    assert.equal(bar.value, 2); assert.equal(bar.max, 4);
    assert.equal(bar.attributes.get('aria-valuetext'), '2 of 4');
    for (const [count, total] of [[2, undefined], [0, 0], [1, 0], [5, 4], [-1, 4], [1.5, 4]]) {
      assert.equal(countedProgress('Recorded', count, total).children.length, 1);
    }
  } finally { page.restore(); }
});

test('automation page reads its own store, preserves a good render on failure and redirects lost sessions', async () => {
  const page = await browser('automation-api.html');
  try {
    const snapshot = {next:'Review <saved> inputs', milestones:[
      {label:'Capture',status:'verified'}, {label:'Owner <img src=x>',status:'reviewed'},
      {label:'Interrupted',status:'failed'}, {label:'Native gate',status:'pending'},
    ]};
    page.reply({digest:'first',observed:'2026-01-02T00:00:00Z',snapshot});
    await page.load('automation-api.js');
    assert.deepEqual(page.requests.map(r => r.path), ['/api/architecture']);
    assert.equal(page.requests[0].options.cache, 'no-store');
    const progress = page.fields.get('api-progress').children[0];
    assert.equal(progress.children[1].value, 2); assert.equal(progress.children[1].max, 4);
    assert.equal(page.fields.get('api-next').textContent, snapshot.next);
    assert.equal(page.fields.get('api-evidence').children[1].textContent, 'Owner <img src=x> · manually reviewed');
    assert.match(page.fields.get('api-evidence').textContent, /evidence failed/);
    assert.match(page.fields.get('api-evidence').textContent, /pending/);
    page.reply({digest:'first',observed:'2026-01-03T00:00:00Z',snapshot});
    await page.refresh();
    assert.equal(page.fields.get('api-progress').children[0], progress);
    const roadmap = {version:1, inventorySha256:'a'.repeat(64), complete:false, prompt:'Run <fixture>',
      families:{Workspace:[{id:'save', label:'Save <data>', description:'Pin the source', coverage:'planned'}]},
      capabilities:[{id:'review', title:'Review evidence', state:'candidate', ownerLayer:'headless', acceptance:'Compare the fixture'}]};
    const full = {...snapshot, roadmap, milestones:[...snapshot.milestones,
      {id:'api-plan-complete', label:'Plan review', status:'pending', acceptance:'Verify the current control inventory'}]};
    page.reply({digest:'roadmap',observed:'2026-01-03T00:01:00Z',snapshot:full});
    await page.refresh();
    const roadmapProgress = page.fields.get('api-progress').children[0];
    assert.equal(page.fields.get('api-plan').hidden, false);
    assert.equal(page.fields.get('goal-text').textContent, 'Run <fixture>');
    assert.match(page.fields.get('api-families').textContent, /Save <data>/);
    assert.match(page.fields.get('api-capabilities').textContent, /Compare the fixture/);
    page.reply({digest:'invalid',observed:'2026-01-03T00:02:00Z',snapshot:{...full, roadmap:{...roadmap, families:{Workspace:[null]}}}});
    await page.refresh();
    assert.equal(page.fields.get('api-progress').children[0], roadmapProgress);
    assert.match(page.fields.get('api-families').textContent, /Save <data>/);
    page.reply(null, 503);
    await page.refresh();
    assert.equal(page.fields.get('api-progress').children[0], roadmapProgress);
    assert.equal(page.fields.get('checkpoint-date').textContent, 'Architecture checkpoint unavailable.');
    page.reply(null, 401);
    await page.refresh();
    assert.deepEqual(page.redirects, ['/']);
  } finally { page.restore(); }
});

test('driving page keeps its own polling and shows the activity or latest-trial next check', async () => {
  const page = await browser('index.html');
  try {
    page.reply({digest:'active',observed:'2026-01-02T00:00:00Z',snapshot:{
      activity:{title:'Driving',stage:'Review',at:'2026-01-02T00:00:00Z',next:'Inspect the control'},trials:[],
    }});
    await page.load('app.js');
    assert.equal(page.fields.get('next').textContent, 'Inspect the control');
    assert.deepEqual(page.requests.map(r => r.path), ['/api/status']);
    page.reply({digest:'trial',observed:'2026-01-03T00:00:00Z',snapshot:{activity:null,trials:[{
      id:'trial-one',title:'Recorded control',at:'2026-01-03T00:00:00Z',passed:true,
      gains:{left:0,right:0},failures:[],next:'Read the retained trial',
    }]}});
    await page.refresh();
    assert.equal(page.fields.get('next').textContent, 'Read the retained trial');
    assert.match(page.fields.get('latest').textContent, /Recorded control/);
    page.reply(null);
    await page.refresh();
    assert.equal(page.fields.get('next').textContent, 'Read the retained trial');
    assert.match(page.fields.get('fresh').textContent, /connection interrupted/);
    assert.ok(page.requests.every(r => r.path === '/api/status'));
  } finally { page.restore(); }
});

test('directory preserves old API and driving fragments without leaving the campaign routes', async () => {
  for (const [hash, target] of [['',null],['#api-label','automation-api'],['#api-progress','automation-api'],['#trial-one','mochi']]) {
    const page = await browser(null, hash);
    try {
      await page.load('directory.js');
      assert.deepEqual(page.redirects, target ? ['/campaigns/' + target + '/' + hash] : []);
      assert.deepEqual(page.requests, []);
    } finally { page.restore(); }
  }
});

test('directory refreshes heartbeat timestamps and preserves its report while offline', async () => {
  const revision = 'a'.repeat(40), digest = 'b'.repeat(64);
  const registry = {dataset:{registryRevision:revision}};
  const work = {dataset:{workDigest:digest}};
  const old = '2026-01-02T00:00:00Z', current = new Date().toISOString();
  const status = {dataset:{registryObserved:old}};
  const workStatus = {dataset:{workObserved:old}};
  const marked = new Map([
    ['[data-registry-revision]', registry], ['[data-work-digest]', work],
    ['[data-registry-observed]', status], ['[data-work-observed]', workStatus],
  ]);
  let tick, loaded = 0, unavailable = false, inspecting = false, nextRevision = revision;
  const source = await readFile(new URL('./public/directory.js', import.meta.url), 'utf8');
  runInNewContext(source, {
    document:{querySelector:selector => marked.get(selector) ?? inspecting, addEventListener() {}},
    location:{pathname:'/campaigns/areas/workflow/', reload:() => loaded++},
    fetch:async path => unavailable ? new Response(null, {status:503}) : path === '/api/campaigns' ?
      Response.json({revision:nextRevision}, {headers:{'X-Registry-Observed':current}}) :
      Response.json({digest}, {headers:{'X-Campaign-Work-Observed':current}}),
    setInterval:callback => { tick = callback; },
  });
  await tick();
  assert.equal(status.textContent, '');
  assert.equal(workStatus.textContent, 'Last observation ' + current);
  unavailable = true;
  await tick();
  assert.equal(status.dataset.registryObserved, current);
  assert.equal(workStatus.dataset.workObserved, current);
  assert.equal(loaded, 0);
  unavailable = false;
  nextRevision = 'c'.repeat(40);
  inspecting = true;
  await tick();
  assert.equal(loaded, 0);
  inspecting = false;
  await tick();
  assert.equal(loaded, 1);
});
