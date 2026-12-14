import {object, safeText, relativePath} from "./public/report-contract.js";

const repository = "mcneds/BeamNG.cad";
const github = "https://github.com/" + repository;
const api = "https://api.github.com/repos/" + repository;
const areasRoot = "tools/campaigns/areas/";
const manifestPath = /^tools\/campaigns\/areas\/([a-z0-9]+(?:-[a-z0-9]+)*)\/campaign\.json$/;
const revisionPattern = /^[a-f0-9]{40}$/;
const encoded = path => path.split("/").map(encodeURIComponent).join("/");
const checkpointUrl = (revision, path) => github + "/blob/" + revision + "/" + encoded(path);
const manifestFields = ["version", "id", "goal", "acceptance", "paths", "sharedPaths", "checks", "reviewers",
  "maxOpen", "warnHours", "warnPaths", "autoMerge", "archived", "integration", "procedure", "checkpoint"];

function validManifest(manifest, id, files) {
  const textList = key => Array.isArray(manifest[key]) && manifest[key].every(value => typeof value === "string" && value.trim());
  const policyPath = path => !/^[/\-]|[:\\]/.test(path) && !path.split("/").includes("..");
  if (!object(manifest) || Object.keys(manifest).length !== manifestFields.length ||
      !manifestFields.every(key => Object.hasOwn(manifest, key)) || id.length > 64 ||
      manifest.id !== id || manifest.version !== 1 || !safeText(manifest.goal, 1200) ||
      !safeText(manifest.acceptance, 1200) || !["paths", "sharedPaths", "checks", "reviewers"].every(textList) ||
      !manifest.paths.length || !["maxOpen", "warnHours", "warnPaths"].every(key =>
        Number.isSafeInteger(manifest[key]) && manifest[key] > 0) ||
      !["autoMerge", "archived"].every(key => typeof manifest[key] === "boolean") ||
      ![...manifest.paths, ...manifest.sharedPaths].every(policyPath) ||
      !manifest.checks.every(check => /^(?:[a-zA-Z0-9_-]+\.ya?ml\/)?[a-zA-Z0-9_][a-zA-Z0-9 _.()-]*$/.test(check)) ||
      !["procedure", "checkpoint"].every(key => relativePath(manifest[key]) && files.has(manifest[key])) ||
      !/\.(json|md)$/.test(manifest.checkpoint)) return false;
  const integration = manifest.integration;
  return integration === null || (object(integration) && Object.keys(integration).length === 4 &&
    ["branch", "owner", "gate", "expires"].every(key => typeof integration[key] === "string" && integration[key].trim()) &&
    /^integration\/[a-z0-9]+(?:-[a-z0-9]+)*$/.test(integration.branch) &&
    /^\d{4}-\d{2}-\d{2}$/.test(integration.expires) && Number.isFinite(Date.parse(integration.expires)));
}

function validPage(page) {
  return object(page) && Object.keys(page).every(key => ["title", "summary", "sections"].includes(key)) &&
    safeText(page.title, 100) && safeText(page.summary, 400) &&
    (!Object.hasOwn(page, "sections") || (Array.isArray(page.sections) && page.sections.length <= 20 &&
      page.sections.every(section => object(section) && Object.keys(section).length === 2 &&
        safeText(section.heading, 100) && safeText(section.text, 2000))));
}

function validFact(fact, prefix, revision) {
  return object(fact) && Object.keys(fact).length === 4 && safeText(fact.summary, 400) && relativePath(fact.evidence) &&
    fact.evidence.startsWith(prefix) && fact.revision === revision && fact.source === "shared revision";
}

export function validRegistry(snapshot) {
  if (!object(snapshot) || Object.keys(snapshot).length !== 2 || typeof snapshot.revision !== "string" ||
      !revisionPattern.test(snapshot.revision) ||
      !Array.isArray(snapshot.areas) || snapshot.areas.length === 0 || snapshot.areas.length > 100) return false;
  const ids = new Set();
  const prefix = github + "/blob/" + snapshot.revision + "/";
  return snapshot.areas.every(row => {
    if (!object(row) || typeof row.id !== "string" || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(row.id) ||
        ids.has(row.id) || typeof row.archived !== "boolean" || row.setup !== "registered" ||
        !safeText(row.goal, 1200) || !safeText(row.acceptance, 1200) || !object(row.checkpoint) ||
        Object.keys(row).length !== (Object.hasOwn(row, "page") ? 9 : 8) || Object.keys(row.checkpoint).length !== 2 ||
        typeof row.checkpoint.url !== "string" || !row.checkpoint.url.startsWith(prefix) ||
        !relativePath(row.checkpoint.url.slice(prefix.length).replaceAll("%20", " ")) || !Array.isArray(row.checkpoint.summary) ||
        row.checkpoint.summary.length > 8 || !row.checkpoint.summary.every(value => safeText(value, 1200)) ||
        (Object.hasOwn(row, "page") && !validPage(row.page))) return false;
    ids.add(row.id);
    const fact = value => validFact(value, areasRoot + row.id + "/", snapshot.revision);
    return (row.implementation === null || fact(row.implementation)) &&
      Array.isArray(row.verified) && row.verified.length <= 20 && row.verified.every(fact);
  });
}

function checkpointSummary(path, contents) {
  if (!contents.trim()) throw new Error("Empty campaign checkpoint");
  let summary;
  if (path.endsWith(".json")) {
    const data = JSON.parse(contents);
    if (!object(data)) throw new Error("Invalid campaign checkpoint");
    const fields = ["status", "next_check", "next"].filter(key => Object.hasOwn(data, key));
    if (!fields.length || fields.some(key => typeof data[key] !== "string" || !data[key].trim())) {
      throw new Error("Incomplete or invalid campaign checkpoint");
    }
    summary = [data.status, data.next_check ?? data.next];
  } else {
    const paragraphs = contents.replaceAll("\r\n", "\n").split(/\n\s*\n/);
    summary = paragraphs.flatMap((paragraph, index) => {
      if (/^Next outcome:/i.test(paragraph)) return [paragraph];
      if (/^## (Current decision|Next outcome)$/i.test(paragraph.trim()) && !paragraphs[index + 1]?.startsWith("#")) {
        return [paragraphs[index + 1]];
      }
      return [];
    });
  }
  return summary.filter(value => safeText(value, 20000)).slice(0, 8)
    .map(value => value.length > 1200 ? value.slice(0, 1199) + "…" : value);
}

export async function buildRegistry(revision, files, read) {
  if (typeof revision !== "string" || !revisionPattern.test(revision) || !files.has("tools/campaigns/campaign.py")) {
    throw new Error("Incomplete campaign file index");
  }
  const manifests = [...files].filter(path => path.startsWith(areasRoot) && path.endsWith("/campaign.json")).sort();
  if (!manifests.length || manifests.length > 100) throw new Error("Invalid campaign manifest count");
  const areas = [];
  for (const path of manifests) {
    const id = path.match(manifestPath)?.[1];
    if (!id) throw new Error("Invalid campaign manifest location");
    const prefix = areasRoot + id + "/";
    const manifest = JSON.parse(await read(path));
    if (!validManifest(manifest, id, files)) throw new Error("Invalid campaign manifest or missing checkpoint/procedure for " + id);
    const {goal, acceptance, archived, checkpoint} = manifest;
    const row = {id, goal, acceptance, archived, setup:"registered", implementation:null, verified:[],
      checkpoint:{url:checkpointUrl(revision, checkpoint), summary:checkpointSummary(checkpoint, await read(checkpoint))}};
    if (files.has(prefix + "page.json")) row.page = JSON.parse(await read(prefix + "page.json"));
    if (files.has(prefix + "dashboard.json")) {
      const report = JSON.parse(await read(prefix + "dashboard.json"));
      if (!object(report) || !Array.isArray(report.verified) || report.verified.length > 20) {
        throw new Error("Invalid dashboard facts for " + id);
      }
      const fact = value => {
        if (!object(value) || Object.keys(value).length !== 2 || !files.has(value.evidence)) {
          throw new Error("Missing or invalid campaign evidence for " + id);
        }
        return {summary:value.summary, evidence:value.evidence, revision, source:"shared revision"};
      };
      row.implementation = report.implementation === null ? null : fact(report.implementation);
      row.verified = report.verified.map(fact);
    }
    areas.push(row);
  }
  const snapshot = {revision, areas};
  if (!validRegistry(snapshot)) throw new Error("Invalid campaign registry report");
  return snapshot;
}

export async function refreshRegistry(env, observed, upstream = fetch) {
  const token = env.CAMPAIGN_GITHUB_READ_TOKEN?.trim();
  async function read(url, stage, accept = "application/vnd.github+json") {
    const headers = {"User-Agent":"BeamNG-cad-campaign-dashboard"};
    if (url === api || url.startsWith(api + "/")) {
      headers.Accept = accept;
      if (token) headers.Authorization = "Bearer " + token;
    }
    const response = await upstream(url, {headers, redirect:"manual", signal:AbortSignal.timeout(10000)});
    if (!response.ok) {
      const limited = response.headers.get("X-RateLimit-Remaining") === "0" ? ", rate limit exhausted" : "";
      throw new Error("Campaign registry source returned " + response.status + " (" + stage + limited + ")");
    }
    return response;
  }
  const store = env.CAMPAIGN.getByName("campaign-registry");
  const response = await store.fetch("https://store/latest");
  if (!response.ok) throw new Error("Campaign registry store unavailable");
  const current = await response.json();
  if (token) {
    const source = await (await read(api, "repository visibility")).json();
    if (source?.full_name !== repository || source.visibility !== "public" || source.private !== false) {
      throw new Error("Campaign registry requires its configured public repository");
    }
  }
  const ref = await (await read(api + "/git/ref/heads/main", "main ref")).json();
  const revision = ref?.object?.sha;
  if (ref?.ref !== "refs/heads/main" || ref.object?.type !== "commit" ||
      typeof revision !== "string" || !revisionPattern.test(revision)) throw new Error("Invalid shared main revision");
  let snapshot;
  if (current?.digest !== revision || !validRegistry(current.snapshot)) {
    const index = await (await read(api + "/git/trees/" + revision + "?recursive=1", "pinned tree")).json();
    if (index?.truncated !== false || !Array.isArray(index.tree)) throw new Error("Incomplete repository file index");
    const files = new Set(index.tree.filter(entry => entry?.type === "blob" && /^100(644|755)$/.test(entry.mode))
      .map(entry => entry.path));
    snapshot = await buildRegistry(revision, files, async path => {
      const url = token ? api + "/contents/" + encoded(path) + "?ref=" + revision :
        "https://raw.githubusercontent.com/" + repository + "/" + revision + "/" + encoded(path);
      return (await read(url, "pinned file", "application/vnd.github.raw+json")).text();
    });
  }
  const result = await store.fetch("https://store/registry", {method:"POST",
    body:JSON.stringify({digest:revision, observed, snapshot})});
  if (result.status !== 204 || result.headers.get("X-Snapshot-Digest") !== revision) {
    throw new Error("Campaign registry update refused: " + result.status);
  }
}
