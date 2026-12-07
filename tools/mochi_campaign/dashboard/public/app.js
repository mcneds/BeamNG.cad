const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const field = id => document.getElementById(id);
const when = iso => new Date(iso).toLocaleString(undefined, {dateStyle:"medium", timeStyle:"short"});
const num = n => Number(n).toLocaleString(undefined, {maximumFractionDigits:2});
let last, offline = false;

function facts(trial) {
  const box = el("div", null, "metrics");
  function fact(label, value) {
    const item = el("div");
    item.append(el("strong", value), el("small", label));
    box.append(item);
  }
  for (const [direction, gain] of Object.entries(trial.gains)) {
    fact(direction[0].toUpperCase() + direction.slice(1) + " path " + (gain < 0 ? "loss" : "gain"), num(Math.abs(gain)) + " mm");
  }
  if (trial.recordings != null) fact("Verified recordings", trial.recordings);
  return box;
}

function trialBody(trial) {
  const body = el("div");
  body.append(el("p", when(trial.at), "meta"));
  const count = trial.failures.length;
  const wheelLoads = count > 0 && trial.failures.every(row => row.metric.endsWith("normal load N"));
  const improvement = trial.gains.left > 0 && trial.gains.right > 0 ? "Path error improved on both turns. " : "";
  const missed = count + (wheelLoads ? " wheel-load " : " ") + (count === 1 ? "check missed its limit." : "checks missed their limits.");
  body.append(el("p", improvement + (trial.passed ? "Passed the listed driving checks." : missed),
    trial.passed ? "result pass" : "result"));
  if (trial.disposition) body.append(el("p", trial.disposition));
  body.append(facts(trial));
  if (count) {
    const list = el("ul");
    for (const row of trial.failures) {
      const measurement = row.observed == null ? row.reason : num(row.observed) + " against a limit of " + num(row.limit);
      const fixture = row.case.replace(/^phase /, "");
      const metric = row.metric.replace(/^(FL|FR|RL|RR) /, (_, wheel) =>
        ({FL:"Front left",FR:"Front right",RL:"Rear left",RR:"Rear right"})[wheel] + " ");
      list.append(el("li", fixture + " · " + metric + " · " + measurement));
    }
    body.append(list);
  }
  if (trial.next) body.append(el("p", "Recorded next check · " + trial.next, "meta"));
  return body;
}

function sources(list) {
  const line = el("p", null, "sources");
  if (!list?.length) return line;
  line.append("Evidence · ");
  for (const [i, source] of list.entries()) {
    if (i) line.append(" · ");
    const node = el(source.trial ? "a" : "span", source.label);
    if (source.trial) node.href = "#" + source.trial;
    line.append(node);
  }
  return line;
}

function expandedKeys(root) {
  return new Set([...root.querySelectorAll("details[open]")].map(node => node.dataset.key));
}

function countedProgress(label, count, total) {
  const known = Number.isSafeInteger(total) && total > 0;
  const caption = label + " · " + num(count) + (known ? " of " + num(total) : "");
  const box = el("div", null, "counted-progress");
  box.append(el("p", caption));
  if (known && Number.isSafeInteger(count) && count >= 0 && count <= total) {
    const bar = el("progress");
    bar.max = total;
    bar.value = count;
    bar.setAttribute("aria-label", label);
    bar.setAttribute("aria-valuetext", count + " of " + total);
    box.append(bar);
  }
  return box;
}

function disclosure(key, label, expanded) {
  const node = el("details");
  node.dataset.key = key;
  node.open = expanded.has(key);
  node.append(el("summary", label));
  return node;
}

function problemBody(p) {
  const body = el("div");
  body.append(el("p", p.finding));
  if (p.next) body.append(el("p", "Next check · " + p.next));
  body.append(el("p", (p.status === "resolved" ? "Deciding evidence · " : "What would close it · ") + p.closure),
    sources(p.sources), el("p", "Updated " + p.updated, "meta"));
  return body;
}

function paintProblems(problems) {
  const root = field("problems"), expanded = expandedKeys(root);
  root.replaceChildren();
  if (!problems) { root.append(el("p", "Awaiting the campaign problem register.")); return; }
  const closed = problems.filter(p => p.status === "resolved");
  if (problems.length) root.append(countedProgress("Tracked questions resolved", closed.length, problems.length));
  const active = problems.filter(p => p.status === "active");
  for (const p of active) root.append(el("p", "Working on now · " + p.system, "meta"), el("h3", p.question), problemBody(p));
  const open = problems.filter(p => p.status === "open");
  if (!active.length && !open.length) root.append(el("p", "No open problems recorded."));
  function appendProblem(parent, p) {
    const detail = disclosure("problem-" + p.id, p.question, expanded);
    detail.append(problemBody(p));
    parent.append(detail);
  }
  for (const system of new Set(open.map(p => p.system))) {
    root.append(el("h3", system, "system"));
    for (const p of open.filter(p => p.system === system)) appendProblem(root, p);
  }
  if (closed.length) {
    const group = disclosure("resolved", "Resolved (" + closed.length + ")", expanded);
    for (const p of closed) appendProblem(group, p);
    root.append(group);
  }
}

function paintLearnings(topics) {
  const root = field("learnings"), select = field("learning-view"), expanded = expandedKeys(root);
  root.replaceChildren();
  const groups = Object.entries(topics || {});
  const all = groups.flatMap(([,rows]) => rows);
  const relevant = all.filter(row => row.relevant);
  select.options[1].textContent = "All topics (" + all.length + " findings)";
  select.hidden = !all.length;
  if (!all.length) { root.append(el("p", "Awaiting reviewed campaign findings.")); return; }
  function findings(rows) {
    const list = el("ul");
    for (const row of rows) {
      const item = el("li", row.text, "learning");
      item.append(sources(row.sources));
      list.append(item);
    }
    return list;
  }
  if (select.value === "relevant") {
    if (relevant.length) root.append(findings(relevant));
    else root.append(el("p", "No findings are linked to the active problem or latest scored trial yet."));
    return;
  }
  for (const [topic, rows] of groups) {
    const group = disclosure("topic-" + topic, topic + " (" + rows.length + ")", expanded);
    group.append(findings(rows));
    root.append(group);
  }
}

field("learning-view").addEventListener("change", () => paintLearnings(last?.snapshot?.learnings));

function showLinkedTrial() {
  const target = document.getElementById(location.hash.slice(1));
  if (!target || !target.id.startsWith("trial-")) return;
  if (target.tagName === "DETAILS") target.open = true;
  target.scrollIntoView();
}
window.addEventListener("hashchange", showLinkedTrial);
document.addEventListener("click", event => {
  const hash = event.target.closest("a")?.hash;
  if (!hash?.startsWith("#trial-")) return;
  const target = document.getElementById(hash.slice(1));
  if (target?.tagName === "DETAILS") target.open = true;
});

function paintAccuracy(report) {
  const root = field("accuracy");
  const reference = field("accuracy-reference")?.value || "matched";
  root.replaceChildren();
  if (!report) {
    root.append(el("p", "Awaiting verified driving measurements."));
    return;
  }
  root.append(el("h3", "Mochi 10 hp · Upper-pickup build"),
    el("p", "1 December 2026 · 14 BeamNG.drive maneuvers, two repeats each.", "meta"));
  const select = el("select");
  select.id = "accuracy-reference";
  const label = el("label", "Simulation reference ");
  label.htmlFor = select.id;
  for (const [value, name] of [["matched", "Build mass"], ["cad", "CAD mass"]]) {
    const option = el("option", name);
    option.value = value;
    select.append(option);
  }
  select.value = reference;
  const bars = el("div");
  const range = values => {
    const low = num(Math.min(...values)), high = num(Math.max(...values));
    return low === high ? low : low + "–" + high;
  };
  function draw() {
    bars.replaceChildren();
    const families = report.references[select.value];
    for (const [key, name] of Object.entries({steering:"Steering", ride:"Ride", propulsion:"Launch and coast",
      braking:"Straight braking", holdout:"Combined braking and turning"})) {
      const count = families[key];
      bars.append(countedProgress(name, count.within, count.total));
    }
    if (report.leftPath) bars.append(el("p", "At 6 m/s, the left turn's mean lateral position differed from this reference by " +
      range(report.leftPath[select.value]) + " m during seconds 3–4."));
  }
  select.addEventListener("change", draw);
  draw();
  root.append(label, select,
    el("p", "Each bar counts maneuver and signal pairs whose RMS error stayed within the engineering tolerance on both repeats. Longer bars mean more signals agreed with the selected simulation reference.", "meta"), bars);
  root.append(el("h3", "Launch and stop", "system"),
    el("p", "The build covered 30 m in " + range(report.launch) + " s and braked from 6 m/s to 0.3 m/s in " + range(report.brake) + " m."),
    el("p", "Real Mochi averaged 4.67–4.93 s over 30 m in three team test series (CVT setups 4–6). The test mass, timing method and CVT setup have yet to be matched to the simulated launch.", "meta"),
    el("p", "In the archived launch model, holding spring preload fixed and changing from CAD to build mass added 0.20 s over 30 m (7.18 to 7.38 s). The native build carries about 101 kg of numerical support mass.", "meta"));
}

function paint(snapshot) {
  const active = field("activity"), latest = field("latest"), history = field("history");
  const expanded = expandedKeys(history);
  active.replaceChildren();
  latest.replaceChildren();
  history.replaceChildren();
  const a = snapshot?.activity;
  if (a) {
    active.append(el("h3", a.title), el("p", a.stage + " · " + when(a.at), "meta"));
    if (a.recorded != null) active.append(countedProgress("Verified recordings", a.recorded, a.planned));
    if (a.detail) active.append(el("p", a.detail));
    if (a.next) active.append(el("p", "Recorded next check · " + a.next));
  } else active.append(el("p", "Awaiting campaign activity."));
  const [first, ...others] = snapshot?.trials || [];
  if (first) {
    const heading = el("h3", first.title);
    if (first.id) heading.id = first.id;
    latest.append(heading, trialBody(first));
  }
  else latest.append(el("p", "Awaiting a scored trial."));
  if (snapshot?.baseline) latest.append(el("p", "Vehicle checkpoint · " + snapshot.baseline.decision + " · " + when(snapshot.baseline.at), "meta"));
  for (const t of others) {
    const detail = disclosure(t.id || t.title + t.at, t.title + " · " + when(t.at), expanded);
    if (t.id) detail.id = t.id;
    detail.append(trialBody(t));
    history.append(detail);
  }
  if (!others.length) history.append(el("p", "No earlier trials reported."));
  paintProblems(snapshot?.problems);
  paintAccuracy(snapshot?.accuracy);
  paintLearnings(snapshot?.learnings);
  if (!last) showLinkedTrial();
}

function freshness() {
  const node = field("fresh");
  if (!last) { node.textContent = offline ? "Dashboard connection unavailable." : "Awaiting the first workstation report."; return; }
  const stale = Date.now() - Date.parse(last.observed) > 180000;
  const label = offline ? "Dashboard connection interrupted" : stale ? "Workstation report overdue" : "Workstation reporting";
  node.textContent = label + " · Last contact " + when(last.observed);
}

async function refresh() {
  try {
    const res = await fetch("/api/status", {cache:"no-store"});
    if (res.status === 401) { location.replace("/"); return; }
    if (!res.ok) throw new Error();
    const data = await res.json();
    if (!last || data?.digest !== last.digest) paint(data?.snapshot);
    last = data;
    offline = false;
  } catch { offline = true; }
  freshness();
  setTimeout(refresh, 30000);
}
refresh();

let lastArchitecture;
async function refreshArchitecture() {
  const box = field("api-progress");
  try {
    const res = await fetch("/api/architecture", {cache:"no-store"});
    if (!res.ok) throw new Error();
    const checkpoint = await res.json();
    if (!checkpoint) {
      box.textContent = "Awaiting the first architecture checkpoint.";
      lastArchitecture = undefined;
    } else if (checkpoint.digest !== lastArchitecture) {
      const {milestones, next} = checkpoint.snapshot;
      const status = m => m.status ?? (m.verified ? "reviewed" : "pending");
      const labels = {verified:"machine verified", reviewed:"manually reviewed", failed:"evidence failed", pending:"pending"};
      const count = milestones.filter(m => ["verified", "reviewed"].includes(status(m))).length;
      const detail = document.createElement("details");
      detail.append(el("summary", "Milestones"));
      const list = document.createElement("ol");
      for (const m of milestones) list.append(el("li", m.label + " \u00b7 " + labels[status(m)]));
      detail.append(list);
      box.replaceChildren(countedProgress("Completed milestones", count, milestones.length),
        el("p", next), el("p", "Checkpoint · " + when(checkpoint.observed), "meta"), detail);
      lastArchitecture = checkpoint.digest;
    }
  } catch {
    if (!lastArchitecture) box.textContent = "Architecture checkpoint unavailable.";
  } finally {
    setTimeout(refreshArchitecture, 30000);
  }
}
refreshArchitecture();
