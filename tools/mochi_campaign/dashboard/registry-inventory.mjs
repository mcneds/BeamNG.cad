import {buildRegistry} from "./registry.mjs";
import {relativePath} from "./public/report-contract.js";

const shaPattern = /^[a-f0-9]{40}$/;
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", {fatal: true});
const hex = bytes => Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");

function decode(value) {
  if (typeof value !== "string") throw new Error("Missing Git object");
  return Uint8Array.from(atob(value), character => character.charCodeAt(0));
}

async function digest(type, bytes) {
  const header = encoder.encode(type + " " + bytes.length + "\0");
  const object = new Uint8Array(header.length + bytes.length);
  object.set(header);
  object.set(bytes, header.length);
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-1", object)));
}

async function tree(sha, trees) {
  if (!shaPattern.test(sha) || !Object.hasOwn(trees, sha)) throw new Error("Missing Git tree");
  const bytes = decode(trees[sha]);
  if (await digest("tree", bytes) !== sha) throw new Error("Git tree does not match its object ID");
  const entries = new Map();
  for (let offset = 0; offset < bytes.length;) {
    const space = bytes.indexOf(32, offset);
    const end = bytes.indexOf(0, offset);
    if (space <= offset || end <= space + 1 || end + 21 > bytes.length) throw new Error("Invalid Git tree row");
    const mode = decoder.decode(bytes.subarray(offset, space));
    const name = decoder.decode(bytes.subarray(space + 1, end));
    if (entries.has(name)) throw new Error("Duplicate Git tree row");
    entries.set(name, {mode, sha:hex(bytes.subarray(end + 1, end + 21))});
    offset = end + 21;
  }
  return entries;
}

const trackedFile = entry => entry?.mode === "100644" || entry?.mode === "100755";

export async function registryFromProof(revision, proof) {
  try {
    const commit = decode(proof?.commit);
    if (commit[45] !== 10 || await digest("commit", commit) !== revision) return null;
    const firstLine = decoder.decode(commit.subarray(0, 45));
    const root = firstLine.match(/^tree ([a-f0-9]{40})$/)?.[1];
    const directories = new Map();
    const files = new Set();
    const content = new Map();
    const read = path => content.get(path);
    function loadTree(sha) {
      if (!directories.has(sha)) directories.set(sha, tree(sha, proof.trees));
      return directories.get(sha);
    }
    async function locate(path) {
      if (!relativePath(path)) throw new Error("Invalid Git path");
      const parts = path.split("/");
      let row = {mode:"40000", sha:root};
      for (const part of parts) {
        if (row?.mode !== "40000") return undefined;
        row = (await loadTree(row.sha)).get(part);
      }
      return row;
    }
    async function include(path, withContent = false) {
      const entry = await locate(path);
      if (!trackedFile(entry)) return false;
      files.add(path);
      if (withContent && !content.has(path)) {
        if (!Object.hasOwn(proof.blobs, entry.sha)) throw new Error("Missing Git blob");
        const blob = decode(proof.blobs[entry.sha]);
        if (await digest("blob", blob) !== entry.sha) throw new Error("Git blob does not match its object ID");
        content.set(path, decoder.decode(blob));
      }
      return true;
    }
    const areasPath = "tools/campaigns/areas";
    const areas = await locate(areasPath);
    if (areas?.mode !== "40000") return null;
    await include("tools/campaigns/campaign.py");
    for (const [name, entry] of await loadTree(areas.sha)) {
      if (entry.mode !== "40000") continue;
      const prefix = areasPath + "/" + name + "/";
      if (!(await include(prefix + "campaign.json", true))) continue;
      const manifest = JSON.parse(read(prefix + "campaign.json"));
      await include(manifest.checkpoint, true);
      await include(manifest.procedure);
      await include(prefix + "page.json", true);
      if (await include(prefix + "dashboard.json", true)) {
        const facts = JSON.parse(read(prefix + "dashboard.json"));
        if (facts.implementation) await include(facts.implementation.evidence);
        for (const fact of facts.verified) await include(fact.evidence);
      }
    }
    return await buildRegistry(revision, files, read);
  } catch {
    return null;
  }
}
