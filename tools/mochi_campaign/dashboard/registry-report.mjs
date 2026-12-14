import {execFileSync} from "node:child_process";
import {buildRegistry} from "./registry.mjs";

const [reference, option] = process.argv.slice(2);
if (!reference || (option && option !== "--manifest-proof") || process.argv.length > 4) {
  throw new Error("Usage: node registry-report.mjs REVISION [--manifest-proof]");
}
const git = (...args) => execFileSync("git", args, {encoding:"utf8", timeout:15000, maxBuffer:8 * 1024 * 1024});
const revision = git("rev-parse", "--verify", "--end-of-options", reference + "^{commit}").trim();
const files = new Set(git("ls-tree", "-rz", "--full-tree", revision).split("\0")
  .filter(entry => /^100(644|755) blob /.test(entry)).map(entry => entry.split("\t")[1]));
const inputs = new Map();
const report = await buildRegistry(revision, files, path => {
  if (!inputs.has(path)) inputs.set(path, git("show", revision + ":" + path));
  return inputs.get(path);
});
if (option) {
  const raw = (...args) => execFileSync("git", args, {timeout:15000, maxBuffer:8 * 1024 * 1024});
  const paths = new Set(["", "tools", "tools/campaigns", "tools/campaigns/areas"]);
  for (const name of git("ls-tree", "-dz", "--name-only", revision + ":tools/campaigns/areas").split("\0").filter(Boolean)) {
    paths.add("tools/campaigns/areas/" + name);
  }
  const required = new Set(inputs.keys());
  required.add("tools/campaigns/campaign.py");
  for (const area of report.areas) {
    const manifest = JSON.parse(inputs.get("tools/campaigns/areas/" + area.id + "/campaign.json"));
    required.add(manifest.procedure);
    for (const fact of [area.implementation, ...area.verified]) {
      if (fact) required.add(fact.evidence);
    }
  }
  for (const path of required) {
    const parts = path.split("/");
    while (parts.length > 1) {
      parts.pop();
      paths.add(parts.join("/"));
    }
  }
  const trees = {};
  for (const path of paths) {
    const ref = path ? revision + ":" + path : revision + "^{tree}";
    trees[git("rev-parse", ref).trim()] = raw("cat-file", "tree", ref).toString("base64");
  }
  const blobs = {};
  for (const path of inputs.keys()) {
    const ref = revision + ":" + path;
    blobs[git("rev-parse", ref).trim()] = raw("cat-file", "blob", ref).toString("base64");
  }
  const proof = {commit:raw("cat-file", "commit", revision).toString("base64"), trees, blobs};
  process.stdout.write(JSON.stringify({revision, proof}) + "\n");
} else {
  process.stdout.write(JSON.stringify(report, null, 2) + "\n");
}
