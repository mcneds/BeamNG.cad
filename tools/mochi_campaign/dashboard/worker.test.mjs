import test from "node:test";
import assert from "node:assert/strict";
import {handle, CampaignStore} from "./worker.mjs";

const origin = "https://mochi.mcneds.dev";
const req = (path, init) => new Request(origin + path, init);
const owner = "100000000000000001";
const env = {MOCHI_DISCORD_CLIENT_ID:"100000000000000002", MOCHI_DISCORD_CLIENT_SECRET:"test-client",
  MOCHI_DISCORD_OWNER_ID:owner, SESSION_KEY:"test-session", MOCHI_PUBLISH_TOKEN:"test-publish"};

test("architecture checkpoints are private and independent of driving heartbeats", async () => {
  const stores = new Map();
  const bound = {...env, CAMPAIGN:{getByName(name) {
    if (!stores.has(name)) {
      const records = new Map();
      const storage = {get:k=>records.get(k), put:(k,v)=>records.set(k,v), transaction:f=>f(storage)};
      const store = new CampaignStore({storage});
      stores.set(name, {fetch:(url,init)=>store.fetch(new Request(url,init))});
    }
    return stores.get(name);
  }}};
  const post = (path, data) => handle(req(path, {method:"POST",
    headers:{Authorization:"Bearer test-publish"},body:JSON.stringify(data)}),bound);
  const api = "/api/architecture";
  assert.equal((await handle(req(api),bound)).status,401);
  assert.equal((await handle(req(api,{method:"POST"}),bound)).status,403);
  const record = {observed:"2025-01-02T00:00:00Z",digest:"b".repeat(64),
    snapshot:{milestones:[{label:"Relocation",status:"verified"}],next:"Capture a full vehicle."}};
  const result = await post(api,record);
  assert.equal(result.status,204);
  assert.equal(result.headers.get("X-Architecture-Digest"),record.digest);
  assert.equal((await post(api,{...record,snapshot:{activity:null,trials:[]}})).status,400);
  assert.equal((await post(api,{...record,digest:"c".repeat(64),observed:"2025-01-01T00:00:00Z"})).status,409);
  const driving = {activity:null,trials:[]};
  assert.equal((await post("/api/publish",{...record,snapshot:driving})).status,204);
  for (const [name, expected] of [["architecture",record.snapshot],["mochi",driving]]) {
    const stored = await (await stores.get(name).fetch("https://store/latest")).json();
    assert.deepEqual(stored.snapshot,expected);
  }
});

test("locked deployment serves a landing page and denies every private route", async () => {
  assert.match(await (await handle(req("/"), {})).text(), /awaiting configuration/);
  for (const path of ["/api/status","/api/architecture","/index.html","/automation-api.html","/app.js","/automation-api.js","/directory.js","/report-ui.js"]) {
    const denied = await handle(req(path), {});
    assert.equal(denied.status,401);
    assert.equal(denied.headers.get("Cache-Control"),"private, no-store");
  }
  assert.equal((await handle(req("/auth/login"), {})).status,503);
  assert.equal((await handle(req("/api/publish",{method:"POST"}), {})).status,403);
});

test("only the owner's state-bound callback issues a valid session", async () => {
  const start = await handle(req("/auth/login"), env);
  const state = new URL(start.headers.get("location")).searchParams.get("state");
  assert.equal(new URL(start.headers.get("location")).searchParams.get("scope"),"identify");
  const cookie = start.headers.get("set-cookie").split(";")[0];
  const callback = s => req("/auth/callback?code=example&state="+s, {headers:{cookie}});
  const discord = id => async url => Response.json(url.endsWith("/token") ? {access_token:"test-access"} : {id});
  assert.equal((await handle(callback("wrong"), env, discord(owner))).status,403);
  assert.equal((await handle(callback(state), env, discord("other"))).status,403);
  const result = await handle(callback(state), env, discord(owner));
  assert.equal(result.status,302);
  const session = result.headers.getSetCookie().find(s => s.startsWith("__Host-mochi_owner")).split(";")[0];
  const privatePages = {...env, ASSETS:{fetch:async url => new Response('asset ' + url.pathname)}};
  const getPage = path => handle(req(path,{headers:{cookie:session}}),privatePages);
  const index = await (await getPage('/campaigns/')).text();
  for (const [slug, title, asset] of [['mochi','Mochi driving verification','/index.html'],['automation-api','Automation API','/automation-api.html']]) {
    const path = '/campaigns/' + slug + '/';
    assert.ok(index.includes('href="' + path + '"'));
    const page = await getPage(path);
    assert.equal(page.status, 200);
    const html = await page.text();
    assert.ok(html.includes('<h1>' + title + '</h1>'));
    assert.ok(html.includes('asset ' + asset));
    assert.ok(!(await (await handle(req(path),privatePages)).text()).includes('asset '));
  }
  assert.equal((await getPage('/campaigns/unknown/')).status, 404);
  const authorized = req("/api/status",{headers:{cookie:session}});
  const bound = {...env, CAMPAIGN:{getByName:() => ({fetch:() => Response.json({example:true})})}};
  assert.deepEqual(await (await handle(authorized,bound)).json(),{example:true});
  assert.equal((await handle(req("/api/status",{headers:{cookie:session+"a"}}),bound)).status,401);
  assert.equal((await handle(authorized,{...bound, MOCHI_DISCORD_OWNER_ID:"100000000000000099"})).status,401);
  assert.equal((await handle(authorized,{})).status,401);
  assert.equal((await handle(req("/api/publish",{method:"POST",headers:{cookie:session}}),env)).status,403);
});

test("publisher can write, heartbeat and recover without losing the last complete report", async () => {
  const memory = new Map();
  const storage = {get:k=>memory.get(k), put:(k,v)=>memory.set(k,v), transaction:fn=>fn(storage)};
  const store = new CampaignStore({storage});
  const bound = {...env, CAMPAIGN:{getByName:()=>({fetch:(url,init)=>store.fetch(new Request(url,init))})}};
  const post = data => handle(req("/api/publish",{method:"POST",headers:{Authorization:"Bearer test-publish"},body:JSON.stringify(data)}),bound);
  const digest = "a".repeat(64), snapshot = {activity:null,trials:[]};
  const first = {observed:"2025-01-01T00:00:00Z",digest};
  assert.equal((await post(first)).status,409);
  assert.equal((await post({...first,snapshot})).status,204);
  assert.equal((await post({...first,observed:"2025-01-01T00:01:00Z"})).status,204);
  assert.equal((await post({...first,snapshot:{activity:{},trials:[]}})).status,204);
  assert.deepEqual(memory.get("latest").snapshot,snapshot);
  assert.equal(memory.get("latest").observed,"2025-01-01T00:01:00Z");
  assert.equal((await handle(req("/api/status",{headers:{Authorization:"Bearer test-publish"}}),bound)).status,401);
});
