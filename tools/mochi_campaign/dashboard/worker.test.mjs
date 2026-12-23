import test from "node:test";
import assert from "node:assert/strict";
import {handle, CampaignStore} from "./worker.mjs";

const origin = "https://mochi.mcneds.dev";
const req = (path, init) => new Request(origin + path, init);
const owner = "100000000000000001";
const env = {MOCHI_DISCORD_CLIENT_ID:"100000000000000002", MOCHI_DISCORD_CLIENT_SECRET:"test-client",
  MOCHI_DISCORD_OWNER_ID:owner, SESSION_KEY:"test-session", MOCHI_PUBLISH_TOKEN:"test-publish"};

test("locked deployment serves a landing page and denies every private route", async () => {
  assert.match(await (await handle(req("/"), {})).text(), /awaiting configuration/);
  for (const path of ["/api/status","/index.html","/app.js"]) assert.equal((await handle(req(path), {})).status,401);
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
