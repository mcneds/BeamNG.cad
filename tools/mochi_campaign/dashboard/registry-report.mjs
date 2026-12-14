import {execFileSync} from "node:child_process";
import {buildRegistry} from "./registry.mjs";

const [reference] = process.argv.slice(2);
if (!reference || process.argv.length !== 3) throw new Error("Usage: node registry-report.mjs REVISION");
const git = (...args) => execFileSync("git", args, {encoding:"utf8", timeout:15000, maxBuffer:8 * 1024 * 1024});
const revision = git("rev-parse", "--verify", "--end-of-options", reference + "^{commit}").trim();
const files = new Set(git("ls-tree", "-rz", "--full-tree", revision).split("\0")
  .filter(entry => /^100(644|755) blob /.test(entry)).map(entry => entry.split("\t")[1]));
const report = await buildRegistry(revision, files, path => git("show", revision + ":" + path));
process.stdout.write(JSON.stringify(report, null, 2) + "\n");
