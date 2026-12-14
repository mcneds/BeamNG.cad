export const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
export const safeText = (value, limit) => typeof value === "string" && value.trim().length > 0 &&
  value.length <= limit && !/[\x00-\x08\x0b\x0c\x0e-\x1f]|\b[a-z]:[\\/]|\\\\|\bfile:|(?:^|[\s("'\x60])\/[^\s/]+|\b(?:persist(?:ent)?(?:Ref(?:erence)?)|nativeRef(?:erence)?)\s*[:=]/i.test(value);
export const relativePath = path => typeof path === "string" && /^[A-Za-z0-9_. -]+(?:\/[A-Za-z0-9_. -]+)*$/.test(path) &&
  path.split("/").every(part => part === part.trim() && part !== "." && part !== "..");
const count = value => Number.isSafeInteger(value) && value >= 0;
const timestamp = value => typeof value === "string" && Number.isFinite(Date.parse(value));
const optionalText = (value, limit) => value === undefined || value === "" || safeText(value, limit);
const list = (value, limit, validate) => Array.isArray(value) && value.length <= limit && value.every(validate);
const kinds = ["records", "operations", "workers", "factories"];
const coverage = ["public", "planned", "interface"];
const statuses = ["verified", "reviewed", "failed", "pending"];
const states = ["exploring", "awaiting-evidence", "ready", "blocked", "in-review", "changes-requested", "awaiting-promotion"];
const id = value => typeof value === "string" && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value);
const onlyFields = (value, fields) => object(value) && Object.keys(value).every(key => fields.includes(key));

export function validDriving(report) {
  if (!object(report)) return false;
  const source = row => object(row) && safeText(row.label, 400) && (row.trial == null || id(row.trial));
  const sources = rows => rows === undefined || list(rows, 100, source);
  const activity = row => object(row) && safeText(row.title, 200) && safeText(row.stage, 100) &&
    timestamp(row.at) && optionalText(row.detail, 1500) && optionalText(row.next, 1500) &&
    (row.recorded == null || count(row.recorded)) && (row.planned == null || count(row.planned));
  const failure = row => object(row) && optionalText(row.case, 500) && optionalText(row.metric, 500) &&
    typeof row.case === "string" && typeof row.metric === "string" &&
    (row.observed === null ? row.limit === null && typeof row.reason === "string" && optionalText(row.reason, 1000) :
      Number.isFinite(row.observed) && Number.isFinite(row.limit));
  const trial = row => object(row) && safeText(row.title, 200) && timestamp(row.at) && typeof row.passed === "boolean" &&
    (row.id == null || id(row.id)) && (row.recordings == null || count(row.recordings)) &&
    optionalText(row.disposition, 1500) && optionalText(row.next, 1500) &&
    object(row.gains) && Object.entries(row.gains).every(([key, value]) => ["left", "right"].includes(key) && Number.isFinite(value)) &&
    list(row.failures, 1000, failure);
  const problem = row => object(row) && id(row.id) && ["active", "resolved", "open"].includes(row.status) &&
    ["system", "question", "finding", "closure", "updated"].every(key => typeof row[key] === "string" && optionalText(row[key], 5000)) &&
    optionalText(row.next, 5000) && sources(row.sources);
  const numericRange = value => list(value, 100, Number.isFinite) && value.length > 0;
  const accuracy = row => object(row) && numericRange(row.launch) && numericRange(row.brake) &&
    ["matched", "cad"].every(reference => object(row.references?.[reference]) &&
      ["steering", "ride", "propulsion", "braking", "holdout"].every(key => {
        const measured = row.references[reference][key];
        return object(measured) && count(measured.within) && count(measured.total) && measured.within <= measured.total;
      }) && (row.leftPath == null || numericRange(row.leftPath[reference])));
  return (report.activity === null || activity(report.activity)) && list(report.trials, 50, trial) &&
    (report.baseline == null || (object(report.baseline) && safeText(report.baseline.decision, 500) && timestamp(report.baseline.at))) &&
    (report.problems == null || list(report.problems, 100, problem)) &&
    (report.accuracy == null || accuracy(report.accuracy)) &&
    (report.learnings == null || (object(report.learnings) && Object.entries(report.learnings).every(([topic, rows]) =>
      safeText(topic, 200) && list(rows, 250, row => object(row) && safeText(row.text, 5000) &&
        typeof row.relevant === "boolean" && sources(row.sources)))));
}

export function validMilestones(report, historical = false) {
  const seen = new Set();
  if (!onlyFields(report, ["next", "milestones", "roadmap"]) ||
      typeof report.next !== "string" || !optionalText(report.next, 400) ||
      !list(report.milestones, 1024, row => {
        const fields = historical ? ["id", "label", "status", "acceptance", "verified"] : ["id", "label", "status", "acceptance"];
        if (!onlyFields(row, fields) || !safeText(row.label, 100) || !optionalText(row.acceptance, 2000) ||
            (row.verified !== undefined && typeof row.verified !== "boolean") ||
            !(statuses.includes(row.status) || (historical && row.status === undefined && typeof row.verified === "boolean"))) return false;
        if (row.id === undefined) return true;
        if (!id(row.id) || seen.has(row.id)) return false;
        seen.add(row.id);
        return true;
      }) || !report.milestones.length) return false;
  if (report.roadmap === undefined) return true;
  if (!validRoadmap(report.roadmap)) return false;
  const final = report.milestones.find(row => row.id === "api-plan-complete");
  const accepted = row => ["verified", "reviewed"].includes(row.status);
  if (!final || !statuses.includes(final.status) || !safeText(final.acceptance, 2000) ||
      accepted(final) !== report.roadmap.complete) return false;
  if (!report.roadmap.complete) return true;
  return report.milestones.every(accepted) &&
    Object.values(report.roadmap.families).every(rows => rows.every(row => row.coverage !== "planned")) &&
    report.roadmap.capabilities.every(row => !["planned", "implementing"].includes(row.state));
}

function validRoadmap(plan) {
  if (!onlyFields(plan, ["version", "prompt", "inventorySha256", "complete", "families", "capabilities"]) ||
      plan.version !== 1 || !safeText(plan.prompt, 16000) ||
      typeof plan.complete !== "boolean" || typeof plan.inventorySha256 !== "string" ||
      !/^[0-9a-f]{64}$/.test(plan.inventorySha256) || !object(plan.families)) return false;
  const families = Object.entries(plan.families);
  const controls = new Set();
  const capabilities = new Set();
  return families.length > 0 && families.length <= 100 && families.every(([family, rows]) =>
    safeText(family, 100) && Array.isArray(rows) && rows.length > 0 && list(rows, 500, row => {
      if (!onlyFields(row, ["id", "label", "description", "coverage", "operations"]) ||
          !id(row.id) || controls.has(row.id) || !safeText(row.label, 200) ||
          !safeText(row.description, 2000) || !coverage.includes(row.coverage) ||
          (row.operations !== undefined && !list(row.operations, 30, operation => safeText(operation, 100))) ||
          (row.coverage === "public" && !row.operations?.length)) return false;
      controls.add(row.id);
      return true;
    })) && list(plan.capabilities, 200, row => {
    if (!onlyFields(row, ["id", "state", "title", "ownerLayer", "acceptance", "milestone"]) ||
        !id(row.id) || capabilities.has(row.id) || !safeText(row.title, 200) ||
        !safeText(row.ownerLayer, 100) || !safeText(row.acceptance, 2000) ||
        (row.milestone != null && !id(row.milestone)) ||
        !["planned", "implementing", "candidate", "deferred"].includes(row.state)) return false;
    capabilities.add(row.id);
    return true;
  });
}

export function validCampaignWork(report) {
  if (!onlyFields(report, ["architecture", "workflow"])) return false;
  const arch = report?.architecture;
  const flow = report?.workflow;
  const seen = new Set();
  const family = row => {
    if (!onlyFields(row, ["id", "rule", "counterexample", "owner", "fixture", ...kinds]) ||
        !id(row.id) || seen.has(row.id) || !safeText(row.rule, 1000) ||
        !safeText(row.counterexample, 1000) || !relativePath(row.owner) || !relativePath(row.fixture) ||
        !kinds.every(key => list(row[key], 500, value => safeText(value, 160)))) return false;
    seen.add(row.id);
    return true;
  };
  const workRow = row => onlyFields(row, ["branch", "title", "next", "state", "pr", "landed", "minutes"]) &&
    (row.pr === null || (count(row.pr) && row.pr > 0 && row.pr <= 999999999)) &&
    row.branch === (row.pr === null ? "Local slice" : "PR #" + row.pr) &&
    row.title === "" && row.next === "" && row.landed === "" && (row.minutes === null || count(row.minutes));
  return onlyFields(arch, ["revision", "date", "routes", "counts", "catalog", "families", "results"]) &&
    typeof arch.revision === "string" && /^[a-f0-9]{40}$/.test(arch.revision) &&
    typeof arch.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(arch.date) && timestamp(arch.date) &&
    count(arch.routes) && arch.routes > 0 && onlyFields(arch.catalog, coverage) &&
    onlyFields(arch.counts, kinds) && coverage.every(key => count(arch.catalog[key])) &&
    coverage.some(key => arch.catalog[key] > 0) && list(arch.families, 100, family) && arch.families.length > 0 &&
    kinds.every(key => arch.counts?.[key] === new Set(arch.families.flatMap(row => row[key])).size) &&
    list(arch.results, 20, value => safeText(value, 400)) &&
    onlyFields(flow, ["active", "merged", "abandoned", "queue", "recent"]) &&
    ["active", "merged", "abandoned"].every(key => count(flow[key])) &&
    list(flow.queue, 30, row => workRow(row) && states.includes(row.state) && row.minutes === null) &&
    list(flow.recent, 8, row => workRow(row) && row.state === "merged") &&
    flow.queue.length === Math.min(flow.active, 30) && flow.recent.length === Math.min(flow.merged, 8);
}
