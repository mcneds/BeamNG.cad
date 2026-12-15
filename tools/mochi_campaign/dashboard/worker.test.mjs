import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {handle, CampaignStore} from "./worker.mjs";
import {refreshRegistry} from "./registry.mjs";

const origin = "https://mochi.mcneds.dev";
const req = (path, init) => new Request(origin + path, init);
const owner = "100000000000000001";
const env = {MOCHI_DISCORD_CLIENT_ID:"100000000000000002", MOCHI_DISCORD_CLIENT_SECRET:"test-client",
  MOCHI_DISCORD_OWNER_ID:owner, SESSION_KEY:"test-session", MOCHI_PUBLISH_TOKEN:"test-publish"};

function isolatedStores() {
  const stores = new Map();
  return {getByName(name) {
    if (!stores.has(name)) {
      const records = new Map();
      const storage = {get:key=>records.get(key), put:(key,value)=>records.set(key,value), transaction:action=>action(storage)};
      const store = new CampaignStore({storage});
      stores.set(name, {fetch:(url,init)=>store.fetch(new Request(url,init))});
    }
    return stores.get(name);
  }};
}

async function ownerCookie() {
  const start = await handle(req("/auth/login"), env);
  const state = new URL(start.headers.get("location")).searchParams.get("state");
  const cookie = start.headers.get("set-cookie").split(";")[0];
  const session = await handle(req("/auth/callback?code=test&state=" + state, {headers:{cookie}}), env,
    async url => Response.json(url.endsWith("/token") ? {access_token:"test-access"} : {id:owner}));
  return session.headers.getSetCookie().find(entry => entry.startsWith("__Host-mochi_owner")).split(";")[0];
}

function registrySource(revision, files, treeChanges = {}) {
  return async (url, options) => {
    assert.equal(options.redirect, "manual");
    if (url.endsWith("/git/ref/heads/main")) {
      return Response.json({ref:"refs/heads/main", object:{type:"commit", sha:revision}});
    }
    if (url.endsWith("/git/trees/" + revision + "?recursive=1")) {
      return Response.json({truncated:false, tree:[...files.keys()].map(path => ({path, type:"blob", mode:"100644"})), ...treeChanges});
    }
    assert.equal(new Headers(options.headers).has("Authorization"), false);
    assert.equal(new URL(url).hostname, "raw.githubusercontent.com");
    const prefix = "/mcneds/BeamNG.cad/" + revision + "/";
    assert.ok(new URL(url).pathname.startsWith(prefix));
    const content = files.get(new URL(url).pathname.slice(prefix.length));
    return new Response(typeof content === "string" ? content : JSON.stringify(content), {status:content === undefined ? 404 : 200});
  };
}

test("pinned registration keeps the complete snapshot after every rejected refresh", async () => {
  const bound = {...env, CAMPAIGN:isolatedStores(), ASSETS:{fetch:async url=>new Response(url.pathname)}};
  const cookie = await ownerCookie();
  const get = path => handle(req(path, {headers:{cookie}}), bound);
  const directory = "/api/campaigns";
  assert.equal((await handle(req(directory), bound)).status, 401);
  assert.equal((await get(directory)).status, 503);
  assert.equal((await get("/campaigns/mochi/")).status, 200);
  const prefix = "tools/campaigns/areas/";
  const manifest = prefix + "handbook/campaign.json";
  const checkpoint = prefix + "handbook/checkpoint.md";
  const page = prefix + "handbook/page.json";
  const area = (id, goal, acceptance) => ({id, version:1, goal, acceptance, archived:false, checkpoint,
    procedure:"tools/campaigns/README.md", paths:[prefix + id + "/*"], sharedPaths:[], checks:[], reviewers:[],
    autoMerge:true, warnHours:24, warnPaths:30, maxOpen:1, integration:null});
  const files = new Map([
    ["tools/campaigns/campaign.py", ""],
    ["tools/campaigns/README.md", "# Campaign policy"],
    [manifest, area("handbook", "Maintain the handbook", "Verify public evidence.")],
    [checkpoint, "# Handbook\n\nNext outcome: Review the guide."],
    [page, {title:"Handbook <script>", summary:"Read the handbook", sections:[{heading:"Notes", text:"<img src=example>"}]}],
    [prefix + "mochi/campaign.json", area("mochi", "Verify recorded evidence", "Preserve scores")],
  ]);
  const revision = "a".repeat(40);
  const initial = "2026-12-01T12:00:00Z";
  const newer = "2026-12-01T12:05:00Z";
  await refreshRegistry(bound, initial, registrySource(revision, files));
  const previous = await (await get(directory)).json();
  assert.equal(previous.revision, revision);
  const html = await (await get("/campaigns/areas/handbook/")).text();
  assert.match(html, /Handbook &lt;script&gt;/);
  assert.match(html, /&lt;img src=example&gt;/);
  assert.match(html, /Next outcome: Review the guide/);
  assert.match(html, /Showing the last synchronized revision/);
  assert.equal((await get("/campaigns/areas/mochi/")).headers.get("Location"), "/campaigns/mochi/");
  assert.equal((await get("/campaigns/areas/unknown/")).status, 404);
  assert.match(await (await get("/campaigns/")).text(), /href="\/campaigns\/areas\/handbook\/"/);
  const badRevision = "b".repeat(40);
  const source = registrySource(badRevision, files);
  await assert.rejects(refreshRegistry(bound, newer, (url, options) => {
    if (url.endsWith("/" + checkpoint)) {
      assert.equal(options.redirect, "manual");
      return Response.redirect("https://example.invalid/checkpoint", 302);
    }
    return source(url, options);
  }), /source returned 302/);
  assert.deepEqual(await (await get(directory)).json(), previous);
  for (const sections of [null, {}, "heading", [null], [{heading:"Heading"}], [{heading:"  ", text:"Body"}]]) {
    const broken = new Map(files).set(page, {title:"Handbook", summary:"Read the handbook", sections});
    await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, broken)), /Invalid campaign registry/);
  }
  const empty = new Map(files);
  empty.delete(checkpoint);
  await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, empty)), /missing checkpoint/);
  const missingProcedure = new Map(files).set(manifest, {...files.get(manifest), procedure:undefined});
  await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, missingProcedure)), /missing checkpoint\/procedure/);
  const malformedCheckpoint = prefix + "handbook/checkpoint.json";
  const incomplete = new Map(files).set(manifest, {...files.get(manifest), checkpoint:malformedCheckpoint})
    .set(malformedCheckpoint, {status:"Running", next:{invalid:"object"}});
  await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, incomplete)), /invalid campaign checkpoint/);
  await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, files, {truncated:true})), /Incomplete/);
  const facts = new Map(files).set(prefix + "handbook/dashboard.json",
    {implementation:null, verified:[{summary:"Verified on a workstation", evidence:"C:/Private/score.json"}]});
  await assert.rejects(refreshRegistry(bound, newer, registrySource(badRevision, facts)), /campaign evidence/);
  assert.deepEqual(await (await get(directory)).json(), previous);
  assert.equal((await (await bound.CAMPAIGN.getByName("campaign-registry").fetch("https://store/latest")).json()).observed, initial);
  assert.equal(await (await bound.CAMPAIGN.getByName("mochi").fetch("https://store/latest")).json(), null);
  assert.equal(await (await bound.CAMPAIGN.getByName("architecture").fetch("https://store/latest")).json(), null);
  await refreshRegistry(bound, newer, registrySource(badRevision, files));
  await refreshRegistry(bound, "2026-12-01T12:10:00Z", async url => {
    assert.match(url, /\/git\/ref\/heads\/main$/);
    return Response.json({ref:"refs/heads/main", object:{type:"commit", sha:badRevision}});
  });
  await assert.rejects(refreshRegistry(bound, initial, registrySource(revision, files)), /update refused/);
  assert.equal((await (await get(directory)).json()).revision, badRevision);

  const authenticated = {...bound, CAMPAIGN:isolatedStores(), CAMPAIGN_GITHUB_READ_TOKEN:"test-github-read"};
  const repoApi = "/repos/mcneds/BeamNG.cad";
  const contents = repoApi + "/contents/";
  const publicRepository = {full_name:"mcneds/BeamNG.cad", private:false, visibility:"public"};
  let fileReads = 0;
  await refreshRegistry(authenticated, initial, async (url, options) => {
    const request = new URL(url);
    const headers = new Headers(options.headers);
    assert.equal(request.origin, "https://api.github.com");
    assert.ok(request.pathname === repoApi || request.pathname.startsWith(repoApi + "/"));
    assert.equal(headers.get("Authorization"), "Bearer test-github-read");
    assert.equal(options.redirect, "manual");
    if (request.pathname === repoApi) return Response.json(publicRepository);
    if (!request.pathname.startsWith(contents)) return registrySource(revision, files)(url, options);
    assert.equal(request.searchParams.get("ref"), revision);
    assert.equal(headers.get("Accept"), "application/vnd.github.raw+json");
    const path = decodeURIComponent(request.pathname.slice(contents.length));
    assert.ok(files.has(path));
    const content = files.get(path);
    fileReads++;
    return new Response(typeof content === "string" ? content : JSON.stringify(content));
  });
  assert.ok(fileReads > 0);
  const storedRegistry = () => authenticated.CAMPAIGN.getByName("campaign-registry").fetch("https://store/latest");
  const saved = await (await storedRegistry()).json();
  assert.deepEqual(saved.snapshot, previous);
  await assert.rejects(refreshRegistry(authenticated, newer, async (url, options) => {
    if (new URL(url).pathname === repoApi) return Response.json(publicRepository);
    assert.match(url, /\/git\/ref\/heads\/main$/);
    assert.equal(new Headers(options.headers).get("Authorization"), "Bearer test-github-read");
    return new Response(null, {status:403, headers:{"X-RateLimit-Remaining":"0"}});
  }), /403 \(main ref, rate limit exhausted\)/);
  await assert.rejects(refreshRegistry(authenticated, newer, async url => {
    assert.equal(new URL(url).pathname, repoApi);
    return Response.json({...publicRepository, private:true, visibility:"private"});
  }), /requires its configured public repository/);
  assert.deepEqual(await (await storedRegistry()).json(), saved);
});

test("the workstation publisher updates only the registry after validating a complete pinned report", async () => {
  const bound = {...env, CAMPAIGN:isolatedStores()};
  const path = "/api/publish/campaign-registry";
  const observed = "2026-12-01T12:00:00Z";
  const later = "2026-12-01T12:05:00Z";
  function packet(timestamp, marker) {
    const trees = {};
    const blobs = {};
    const objectId = (kind, bytes) => createHash("sha1").update(kind + " " + bytes.length + "\0").update(bytes).digest("hex");
    function blob(value) {
      const data = Buffer.from(value);
      const sha = objectId("blob", data);
      blobs[sha] = data.toString("base64");
      return sha;
    }
    function tree(rows) {
      const data = Buffer.concat(rows.flatMap(([mode, name, sha]) => [
        Buffer.from(mode + " " + name + "\0"), Buffer.from(sha, "hex"),
      ]));
      const sha = objectId("tree", data);
      trees[sha] = data.toString("base64");
      return sha;
    }
    const directory = (name, sha) => tree([["40000", name, sha]]);
    const areaTree = id => tree([
      ["100644", "campaign.json", blob(JSON.stringify({
        id, version:1, archived:false, goal:"Maintain the handbook", acceptance:"Verify public evidence",
        checkpoint:"tools/campaigns/areas/" + id + "/checkpoint.md", procedure:"tools/campaigns/campaign.py",
        paths:["tools/campaigns/areas/" + id + "/*"], sharedPaths:[], checks:[], reviewers:[],
        autoMerge:true, warnHours:24, warnPaths:30, maxOpen:1, integration:null,
      }))],
      ["100644", "checkpoint.md", blob("# Checkpoint\n\nNext outcome: Review the guide.")],
    ]);
    const handbook = areaTree("handbook");
    const workflow = areaTree("workflow");
    const areas = tree([["40000", "handbook", handbook], ["40000", "workflow", workflow]]);
    const root = directory("tools", directory("campaigns", tree([
      ["40000", "areas", areas], ["100644", "campaign.py", blob("Campaign workflow")],
    ])));
    const commit = Buffer.from("tree " + root + "\n\n" + marker);
    const revision = objectId("commit", commit);
    const rows = ["handbook", "workflow"].map(id => ({
      id, setup:"registered", goal:"Maintain the handbook", acceptance:"Verify public evidence",
      archived:false, implementation:null, verified:[],
      checkpoint:{url:"https://github.com/mcneds/BeamNG.cad/blob/" + revision + "/tools/campaigns/areas/" + id + "/checkpoint.md",
        summary:["Next outcome: Review the guide."]},
    }));
    return {payload:{digest:revision, observed:timestamp, proof:{commit:commit.toString("base64"), trees, blobs}},
      snapshot:{revision, areas:rows}, workflow};
  }
  const record = ({payload, snapshot}) => ({digest:payload.digest, observed:payload.observed, snapshot});
  const send = (value, headers = {Authorization:"Bearer " + env.MOCHI_PUBLISH_TOKEN}) =>
    handle(req(path, {method:"POST", headers, body:JSON.stringify(value)}), bound);
  const stored = name => bound.CAMPAIGN.getByName(name).fetch("https://store/latest").then(reply => reply.json());
  const first = packet(observed, "first");
  const next = packet(later, "next");
  assert.equal((await send(first.payload, {cookie:await ownerCookie()})).status, 403);
  const accepted = await send(first.payload);
  assert.equal(accepted.status, 204);
  assert.equal(accepted.headers.get("X-Campaign-Registry-Digest"), first.payload.digest);
  assert.deepEqual(await stored("campaign-registry"), record(first));
  assert.equal((await send({digest:next.payload.digest, observed:later})).status, 400);
  const partial = structuredClone(next.payload);
  delete partial.proof.trees[next.workflow];
  assert.equal((await send(partial)).status, 400);
  const unproven = {...next.payload, proof:{...next.payload.proof, commit:first.payload.proof.commit}};
  assert.equal((await send(unproven)).status, 400);
  const forged = structuredClone(next.payload);
  const checkpoint = Object.keys(forged.proof.blobs).find(sha =>
    Buffer.from(forged.proof.blobs[sha], "base64").toString().startsWith("# Checkpoint"));
  forged.proof.blobs[checkpoint] = Buffer.from("A forged checkpoint").toString("base64");
  assert.equal((await send(forged)).status, 400);
  const invented = structuredClone(next.snapshot);
  invented.areas[0].checkpoint.url += ".missing";
  assert.equal((await send({...next.payload, snapshot:invented})).status, 400);
  assert.deepEqual(await stored("campaign-registry"), record(first));
  assert.equal((await send(next.payload)).status, 204);
  assert.equal((await send(first.payload)).status, 409);
  assert.equal((await send({...next.payload, observed})).status, 409);
  assert.deepEqual(await stored("campaign-registry"), record(next));
  for (const name of ["mochi", "architecture", "campaign-work"]) assert.equal(await stored(name), null);
});

test("an API roadmap upgrade preserves accepted evidence and refuses inconsistent or opaque updates", async () => {
  const bound = {...env, CAMPAIGN:isolatedStores()};
  const cookie = await ownerCookie();
  const api = "/api/architecture";
  const publish = payload => handle(req(api, {method:"POST", headers:{Authorization:"Bearer test-publish"},
    body:JSON.stringify(payload)}), bound);
  const read = async () => (await handle(req(api, {headers:{cookie}}), bound)).json();
  const legacy = {observed:"2026-12-01T12:00:00Z", digest:"a".repeat(64),
    snapshot:{milestones:[{label:"Saved inputs",status:"verified"}], next:"Review the result."}};
  assert.equal((await publish(legacy)).status, 204);
  assert.equal((await publish({...legacy, snapshot:{next:legacy.snapshot.next, milestones:legacy.snapshot.milestones}})).status, 204);
  assert.equal((await publish({...legacy, observed:"2026-12-01T12:01:00Z",
    snapshot:{...legacy.snapshot, next:"Replace the next check."}})).status, 409);
  assert.deepEqual(await read(), legacy);
  const roadmap = {version:1, inventorySha256:"0".repeat(64), complete:false, prompt:"Review the saved workflow.",
    families:{Fixture:[{id:"save", label:"Save", description:"Save the inputs.", coverage:"planned"}]}, capabilities:[]};
  const upgraded = {observed:"2026-12-01T12:05:00Z", digest:"b".repeat(64), snapshot:{
    ...legacy.snapshot, milestones:[...legacy.snapshot.milestones, {id:"api-plan-complete", label:"Plan review",
      status:"pending", acceptance:"Verify all declared controls."}], roadmap,
  }};
  assert.equal((await publish({...upgraded, observed:legacy.observed})).status, 409);
  const installed = await publish(upgraded);
  assert.equal(installed.status, 204);
  assert.equal(installed.headers.get("X-Architecture-Digest"), upgraded.digest);
  for (const alter of [
    snapshot => snapshot.milestones[1].status = "reviewed",
    snapshot => snapshot.roadmap.complete = true,
    snapshot => snapshot.milestones.pop(),
    snapshot => snapshot.roadmap.families.Fixture[0].localPath = "C:/private/result.json",
  ]) {
    const snapshot = structuredClone(upgraded.snapshot);
    alter(snapshot);
    assert.equal((await publish({snapshot, observed:"2026-12-01T12:07:00Z", digest:"c".repeat(64)})).status, 400);
  }
  assert.deepEqual(await read(), upgraded);
});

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

test("campaign work accepts only a complete, privacy-safe report and confirms the accepted digest", async () => {
  const bound = {...env, CAMPAIGN:isolatedStores()};
  const path = "/api/publish/campaign-work";
  const post = data => handle(req(path, {method:"POST", headers:{Authorization:"Bearer test-publish"},
    body:JSON.stringify(data)}), bound);
  const cookie = await ownerCookie();
  const check = () => handle(req("/api/campaign-work/revision", {headers:{cookie}}), bound);
  const observed = "2026-12-01T12:00:00Z", digest = "a".repeat(64);
  const snapshot = {
    architecture:{revision:"b".repeat(40), date:"2026-12-01", routes:1, results:[],
      counts:{records:0, operations:1, workers:0, factories:0}, catalog:{public:1, interface:0, planned:0},
      families:[{id:"fixture", rule:"Validate input", counterexample:"Missing input", owner:"ARCHITECTURE.md",
        fixture:"tests/test_example.py", records:[], operations:["project.example"], workers:[], factories:[]}]},
    workflow:{active:1, merged:0, abandoned:0, recent:[],
      queue:[{branch:"Local slice", title:"", next:"", state:"blocked", pr:null, landed:"", minutes:null}]},
  };
  assert.equal((await check()).status, 503);
  assert.equal((await handle(req("/api/campaign-work/revision"), bound)).status, 401);
  assert.equal((await handle(req(path, {method:"POST", headers:{cookie}}), bound)).status, 403);
  assert.equal((await post({observed, digest})).status, 409);
  const first = await post({observed, digest, snapshot});
  assert.equal(first.status, 204);
  assert.equal(first.headers.get("X-Campaign-Work-Digest"), digest);
  for (const edit of [
    report => delete report.workflow,
    report => report.architecture.families[0].workers = null,
    report => report.architecture.counts.operations = 99,
    report => report.workflow.queue[0].next = "Open C:\\Private\\file",
    report => report.workflow.queue[0].branch = "secret/path",
    report => report.workflow.active = 5,
  ]) {
    const bad = structuredClone(snapshot);
    edit(bad);
    assert.equal((await post({observed:"2026-12-01T12:01:00Z", digest:"c".repeat(64), snapshot:bad})).status, 400);
  }
  assert.equal((await post({observed:"2026-12-01T11:59:00Z", digest:"d".repeat(64), snapshot})).status, 409);
  assert.equal((await post({observed, digest:"c".repeat(64), snapshot})).status, 409);
  assert.deepEqual(await (await check()).json(), {digest});
  const store = bound.CAMPAIGN.getByName("campaign-work");
  assert.deepEqual(await (await store.fetch("https://store/latest")).json(), {observed, digest, snapshot});
  const heartbeat = await post({observed:"2026-12-01T12:02:00Z", digest});
  assert.equal(heartbeat.status, 204);
  assert.equal(heartbeat.headers.get("X-Campaign-Work-Digest"), digest);
  for (const name of ["architecture", "mochi", "campaign-registry"]) {
    assert.equal(await (await bound.CAMPAIGN.getByName(name).fetch("https://store/latest")).json(), null);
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
  assert.equal((await post({...first,snapshot:{activity:{},trials:[]}})).status,400);
  assert.deepEqual(memory.get("latest").snapshot,snapshot);
  assert.equal(memory.get("latest").observed,"2025-01-01T00:01:00Z");
  assert.equal((await handle(req("/api/status",{headers:{Authorization:"Bearer test-publish"}}),bound)).status,401);
});
