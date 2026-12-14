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

export async function coversManifestInventory(snapshot, proof) {
  try {
    const commit = decode(proof?.commit);
    if (commit[45] !== 10) return false;
    if (await digest("commit", commit) !== snapshot.revision) return false;
    const firstLine = decoder.decode(commit.subarray(0, 45));
    const root = firstLine.match(/^tree ([a-f0-9]{40})$/)?.[1];
    let directory = await tree(root, proof.trees);
    for (const part of ["tools", "campaigns", "areas"]) {
      const entry = directory.get(part);
      if (entry?.mode !== "40000") return false;
      directory = await tree(entry.sha, proof.trees);
    }
    const reports = new Map(snapshot.areas.map(row => [row.id, row]));
    for (const [name, entry] of directory) {
      if (entry.mode !== "40000") continue;
      const area = await tree(entry.sha, proof.trees);
      if (!trackedFile(area.get("campaign.json"))) continue;
      const row = reports.get(name);
      if (!row || trackedFile(area.get("page.json")) !== Object.hasOwn(row, "page")) return false;
      reports.delete(name);
    }
    return reports.size === 0;
  } catch {
    return false;
  }
}
