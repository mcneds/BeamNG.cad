import {refreshRegistry, validRegistry} from "./registry.mjs";
import {coversManifestInventory} from "./registry-inventory.mjs";
import {object, validCampaignWork, validDriving, validMilestones} from "./public/report-contract.js";
import {areaSummary, directoryCards, escapeHtml, workReport} from "./area_reports.mjs";

const origin = "https://mochi.mcneds.dev";
const text = new TextEncoder();
const stateCookie = "__Host-mochi_state";
const sessionCookie = "__Host-mochi_owner";
const overdue = 15 * 60 * 1000;
const encode = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));
const configured = env => /^\d{15,22}$/.test(env.MOCHI_DISCORD_OWNER_ID || "") &&
  /^\d{15,22}$/.test(env.MOCHI_DISCORD_CLIENT_ID || "") && env.MOCHI_DISCORD_CLIENT_SECRET && env.SESSION_KEY;

function response(body, status = 200, headers = {}) {
  const res = new Response(body, { status, headers });
  res.headers.set("Cache-Control", "private, no-store");
  res.headers.set("Referrer-Policy", "no-referrer");
  res.headers.set("X-Content-Type-Options", "nosniff");
  res.headers.set("X-Robots-Tag", "noindex, nofollow");
  res.headers.set("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'");
  return res;
}

function cookie(name, value, seconds) {
  return name + "=" + value + "; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=" + seconds;
}

function readCookie(request, name) {
  const entry = (request.headers.get("Cookie") || "").split(/;\s*/).find(pair => pair.startsWith(name + "="));
  return entry?.slice(name.length + 1);
}

async function signature(env, message) {
  const key = await crypto.subtle.importKey("raw", text.encode(env.SESSION_KEY), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return encode(await crypto.subtle.sign("HMAC", key, text.encode(message)));
}

async function equal(left, right) {
  if (!left || !right) return false;
  const hash = value => crypto.subtle.digest("SHA-256", text.encode(value));
  const [a, b] = await Promise.all([hash(left), hash(right)]);
  const av = new Uint8Array(a), bv = new Uint8Array(b);
  let diff = 0;
  for (let i = 0; i < av.length; i++) diff |= av[i] ^ bv[i];
  return diff === 0;
}

async function isOwner(request, env) {
  if (!configured(env)) return false;
  const token = readCookie(request, sessionCookie) || "";
  const [id, expiry, mac, extra] = token.split(".");
  if (extra !== undefined || id !== env.MOCHI_DISCORD_OWNER_ID || !/^\d{10}$/.test(expiry) || +expiry <= Date.now() / 1000) return false;
  return equal(mac, await signature(env, id + "." + expiry));
}

function landing(ready) {
  const action = ready ? '<a class="button" href="/auth/login">Sign in with Discord</a>' : '<p>Owner sign-in is awaiting configuration.</p>';
  return response('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Campaigns · Owner access</title><link rel="stylesheet" href="/style.css"><main class="entry"><p class="label">BeamNG.cad</p><h1>BeamNG.cad campaigns</h1>' + action + '</main></html>', 200, {"Content-Type":"text/html; charset=utf-8"});
}

async function login(request, env, url, upstream) {
  if (!configured(env)) return response("Owner sign-in is awaiting configuration.", 503);
  const callback = origin + "/auth/callback";
  if (url.pathname === "/auth/login") {
    const state = random();
    const params = new URLSearchParams({client_id: env.MOCHI_DISCORD_CLIENT_ID, response_type: "code",
      scope: "identify", state, redirect_uri: callback});
    return response(null, 302, {Location: "https://discord.com/oauth2/authorize?" + params, "Set-Cookie": cookie(stateCookie, state, 300)});
  }
  const clearState = cookie(stateCookie, "", 0);
  if (!url.searchParams.get("code") || !(await equal(readCookie(request, stateCookie), url.searchParams.get("state")))) {
    return response("Sign-in request expired or cancelled.", 403, {"Set-Cookie": clearState});
  }
  try {
    const token = await upstream("https://discord.com/api/v10/oauth2/token", {method:"POST",
      body: new URLSearchParams({grant_type:"authorization_code", client_id: env.MOCHI_DISCORD_CLIENT_ID,
        client_secret: env.MOCHI_DISCORD_CLIENT_SECRET, redirect_uri:callback, code:url.searchParams.get("code")})});
    if (!token.ok) throw new Error();
    const {access_token} = await token.json();
    if (!access_token) throw new Error();
    const user = await upstream("https://discord.com/api/v10/users/@me", {headers:{Authorization:"Bearer " + access_token}});
    if (!user.ok) throw new Error();
    if ((await user.json()).id !== env.MOCHI_DISCORD_OWNER_ID) return response("Owner access only.", 403, {"Set-Cookie":clearState});
    const seconds = 7 * 86400;
    const value = env.MOCHI_DISCORD_OWNER_ID + "." + (Math.floor(Date.now()/1000) + seconds);
    const res = response(null, 302, {Location:"/", "Set-Cookie":clearState});
    res.headers.append("Set-Cookie", cookie(sessionCookie, value + "." + await signature(env, value), seconds));
    return res;
  } catch {
    return response("Discord sign-in could not be completed. Return to the dashboard to retry.", 502, {"Set-Cookie":clearState});
  }
}

export class CampaignStore {
  constructor(ctx) { this.storage = ctx.storage; }
  async fetch(request) {
    if (request.method === "GET") return Response.json(await this.storage.get("latest") || null);
    const value = await request.json();
    const registry = new URL(request.url).pathname === "/registry";
    if (registry && value.snapshot && (!validRegistry(value.snapshot) || value.digest !== value.snapshot.revision)) {
      return new Response(null, {status:400});
    }
    const result = await this.storage.transaction(async txn => {
      const current = await txn.get("latest");
      if (!value.snapshot && value.digest !== current?.digest) return {status:409};
      if (current && Date.parse(current.observed) > Date.parse(value.observed)) {
        return registry ? {status:409} : {status:204, digest:current.digest};
      }
      if (current && current.digest !== value.digest && Date.parse(current.observed) === Date.parse(value.observed)) {
        return {status:409};
      }
      if (current?.digest === value.digest && value.snapshot) {
        const same = canonicalSnapshot(current.snapshot) === canonicalSnapshot(value.snapshot);
        const repair = registry && !validRegistry(current.snapshot);
        if (!same && !repair) return {status:409};
      }
      await txn.put("latest", {snapshot:value.snapshot ?? current.snapshot, digest:value.digest, observed:value.observed});
      return {status:204, digest:value.digest};
    });
    return new Response(null, {status:result.status, headers:result.digest ? {"X-Snapshot-Digest":result.digest} : {}});
  }
}

function canonicalSnapshot(snapshot) {
  return JSON.stringify(snapshot, (_key, value) => object(value) ?
    Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
}

const campaigns = [
  {slug:'mochi', name:'Mochi driving verification', summary:'Driving accuracy, scored trials and open vehicle questions.', fragment:'/index.html', script:'/app.js'},
  {slug:'automation-api', name:'Automation API', summary:'Implementation milestones, verification status and the next API check.', fragment:'/automation-api.html', script:'/automation-api.js'},
];
function campaignPage(title, body, script) {
  return response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${title} · BeamNG.cad</title><link rel="stylesheet" href="/style.css"><script type="module" src="${script}"></script></head><body><header><a href="/campaigns/">BeamNG.cad campaigns</a><form action="/auth/logout" method="post"><button>Sign out</button></form></header><main><h1>${title}</h1>${body}</main></body></html>`, 200, {'Content-Type':'text/html; charset=utf-8'});
}

async function readRegistry(env) {
  try {
    const response = await env.CAMPAIGN.getByName("campaign-registry").fetch("https://store/latest");
    if (!response.ok) return null;
    const stored = await response.json();
    return validRegistry(stored?.snapshot) && stored.digest === stored.snapshot.revision &&
      Number.isFinite(Date.parse(stored.observed)) ? stored : null;
  } catch {
    return null;
  }
}

async function readCampaignWork(env) {
  try {
    const response = await env.CAMPAIGN.getByName("campaign-work").fetch("https://store/latest");
    if (!response.ok) return null;
    const stored = await response.json();
    return validCampaignWork(stored?.snapshot) && typeof stored.digest === "string" &&
      /^[a-f0-9]{64}$/.test(stored.digest) && Number.isFinite(Date.parse(stored.observed)) ? stored : null;
  } catch {
    return null;
  }
}

export async function handle(request, env, upstream = fetch) {
  const url = new URL(request.url);
  const path = url.pathname;
  const architecture = path === "/api/architecture";
  const campaignWork = path === "/api/publish/campaign-work";
  const registryPublish = path === "/api/publish/campaign-registry";
  if (path === "/api/publish" || campaignWork || registryPublish || (architecture && request.method === "POST")) {
    if (request.method !== "POST") return response(null, 405);
    if (!env.MOCHI_PUBLISH_TOKEN || !(await equal(request.headers.get("Authorization"), "Bearer " + env.MOCHI_PUBLISH_TOKEN))) return response(null, 403);
    const body = await request.text();
    const bytes = text.encode(body).length;
    if (bytes > (architecture ? 512000 : 96000)) return response(null, 413);
    let value;
    try { value = JSON.parse(body); } catch { return response(null, 400); }
    if (bytes > 96000 && !value?.snapshot?.roadmap) return response(null, 413);
    const digestPattern = registryPublish ? /^[a-f0-9]{40}$/ : /^[a-f0-9]{64}$/;
    const fields = registryPublish ? ["digest", "observed", "snapshot", "proof"] : ["digest", "observed", "snapshot"];
    if (!object(value) || Object.keys(value).some(key => !fields.includes(key)) ||
        typeof value.digest !== "string" || !digestPattern.test(value.digest) ||
        typeof value.observed !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value.observed) ||
        !Number.isFinite(Date.parse(value.observed)) ||
        Date.parse(value.observed) > Date.now() + 60000 ||
        (registryPublish ? !validRegistry(value.snapshot) || value.snapshot.revision !== value.digest :
          architecture ? !validMilestones(value.snapshot) :
          ("snapshot" in value && !(campaignWork ? validCampaignWork : validDriving)(value.snapshot)))) return response(null, 400);
    if (registryPublish) {
      const {digest, observed, snapshot, proof} = value;
      if (!(await coversManifestInventory(snapshot, proof))) return response(null, 400);
      const registry = env.CAMPAIGN.getByName("campaign-registry");
      const saved = await registry.fetch("https://store/registry", {method:"POST",body:JSON.stringify({digest, observed, snapshot})});
      if (saved.status !== 204) return response(null, saved.status);
      if (saved.headers.get("X-Snapshot-Digest") !== value.digest) return response(null, 409);
      return response(null, 204, {"X-Campaign-Registry-Digest":value.digest});
    }
    const store = env.CAMPAIGN.getByName(campaignWork ? "campaign-work" : architecture ? "architecture" : "mochi");
    const saved = await store.fetch("https://store/update", {method:"POST",body});
    if ((architecture || campaignWork) && saved.status === 204) {
      if (saved.headers.get("X-Snapshot-Digest") !== value.digest) return response(null, 409);
      return response(null, 204, {[campaignWork ? "X-Campaign-Work-Digest" : "X-Architecture-Digest"]:value.digest});
    }
    return response(null, saved.status);
  }
  if (path === "/auth/logout" && request.method === "POST") {
    if (request.headers.get("Origin") !== origin) return response(null, 403);
    return response(null, 303, {Location:"/", "Set-Cookie":cookie(sessionCookie,"",0)});
  }
  if (request.method !== "GET") return response(null, 405);
  if (path === "/auth/login" || path === "/auth/callback") return login(request, env, url, upstream);
  if (path !== "/style.css") {
    const campaign = campaigns.find(c => path === "/campaigns/" + c.slug + "/");
    const area = /^\/campaigns\/areas\/([a-z0-9]+(?:-[a-z0-9]+)*)\/$/.exec(path)?.[1];
    const directory = path === "/" || path === "/campaigns/";
    if (!(await isOwner(request, env))) return directory || campaign || area ? landing(configured(env)) : response(null, 401);
    if (path === "/api/status" || architecture) {
      const stored = await env.CAMPAIGN.getByName(architecture ? "architecture" : "mochi").fetch("https://store/latest");
      return response(stored.body, 200, {"Content-Type":"application/json"});
    }
    if (path === "/api/campaign-work/revision") {
      const stored = await readCampaignWork(env);
      if (!stored) return response(null, 503);
      return response(JSON.stringify({digest:stored.digest}), 200,
        {"Content-Type":"application/json", "X-Campaign-Work-Observed":stored.observed});
    }
    if (directory || campaign || area || path === "/api/campaigns") {
      const registry = await readRegistry(env);
      const areas = registry?.snapshot.areas ?? [];
      const registryMarker = '<span hidden data-registry-revision="' + (registry?.snapshot.revision ?? "") + '"></span>';
      const status = '<p class="meta" data-registry-observed="' + (registry ? escapeHtml(registry.observed) : "") + '">' +
        (!registry ? "Campaign registry unavailable." : Date.now() - Date.parse(registry.observed) > overdue ?
          "Campaign registry overdue. Showing the last synchronized revision." : "") + "</p>";
      if (path === "/api/campaigns") {
        if (!registry) return response(null, 503);
        return response(JSON.stringify(registry.snapshot), 200,
          {"Content-Type":"application/json", "X-Registry-Observed":registry.observed});
      }
      if (directory) return campaignPage("Campaigns", registryMarker + status + directoryCards(campaigns, areas), "/directory.js");
      const row = areas.find(item => item.id === (area ?? campaign.slug));
      if (area) {
        if (campaigns.some(item => item.slug === area)) return response(null, 302, {Location:"/campaigns/" + area + "/"});
        if (!registry) return response("Campaign registry unavailable.", 503);
        if (!row) return response(null, 404);
        let extra = "";
        if (area === "architecture" || area === "workflow") {
          const stored = await readCampaignWork(env);
          extra = '<span hidden data-work-digest="' + (stored?.digest ?? "") + '"></span>' +
            workReport(area, stored, registry.snapshot.revision);
        }
        return campaignPage(escapeHtml(row.page?.title ?? row.id), registryMarker + status + extra + areaSummary(row), "/directory.js");
      }
      const fragment = await env.ASSETS.fetch(new URL(campaign.fragment, url));
      if (!fragment.ok) return response(null, fragment.status);
      const extra = row ? "<details><summary>Campaign checkpoint and criteria</summary>" + areaSummary(row) + "</details>" : "";
      return campaignPage(escapeHtml(row?.page?.title ?? campaign.name), await fragment.text() + extra, campaign.script);
    }
    if (!["/directory.js", "/report-ui.js", "/report-contract.js", ...campaigns.map(c => c.script)].includes(path)) {
      return response(null, 404);
    }
  }
  const asset = await env.ASSETS.fetch(new URL(path, url));
  return response(asset.body, asset.status, {"Content-Type":asset.headers.get("Content-Type") || "text/plain"});
}

export default {
  fetch(request, env) { return handle(request, env); },
  async scheduled(event, env) {
    await refreshRegistry(env, new Date(event.scheduledTime).toISOString());
  },
};
