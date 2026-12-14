import { el, field, when, countedProgress } from './report-ui.js';
import { validMilestones } from './report-contract.js';

let digest, families = {};
const filter = field('coverage-filter');
function renderFamilies() {
  const box = field('api-families');
  const expanded = new Set([...box.querySelectorAll('details[open]')].map(node => node.dataset.family));
  const groups = [];
  for (const [family, controls] of Object.entries(families)) {
    const rows = controls.filter(row => filter.value === 'all' || row.coverage === filter.value);
    if (!rows.length) continue;
    const group = el('details');
    group.dataset.family = family;
    group.open = expanded.has(family);
    group.append(el('summary', family + ' · ' + rows.length));
    const list = el('ul');
    for (const row of rows) {
      const item = el('li');
      item.append(el('strong', row.label), el('p', row.description),
        el('small', [row.coverage, row.id, ...(row.operations ?? [])].join(' · ')));
      list.append(item);
    }
    group.append(list);
    groups.push(group);
  }
  box.replaceChildren(...(groups.length ? groups : [el('p', 'No controls in this view.')]));
}
filter.addEventListener('change', renderFamilies);

function renderInventory(roadmap, milestones) {
  field('api-plan').hidden = !roadmap;
  families = roadmap?.families ?? {};
  if (!roadmap) return;
  const controls = Object.values(families).flat();
  const count = status => controls.filter(row => row.coverage === status).length;
  field('plan-status').textContent = (roadmap.complete ? 'Implementation complete' : 'Implementation in progress') +
    ' · ' + count('planned') + ' planned · ' + count('public') + ' public · ' + count('interface') + ' interface only';
  field('api-criterion').textContent = milestones.find(row => row.id === 'api-plan-complete')?.acceptance ?? '';
  field('goal-text').textContent = roadmap.prompt;
  field('api-capabilities').replaceChildren(...(roadmap.capabilities.length ? roadmap.capabilities.map(row => {
    const item = el('li');
    item.append(el('strong', row.title), el('p', row.acceptance), el('small', row.ownerLayer + ' · ' + row.state));
    return item;
  }) : [el('li', 'No outstanding capabilities.')]));
  renderFamilies();
}

async function refresh() {
  const stamp = field('checkpoint-date');
  try {
    const response = await fetch('/api/architecture', {cache: 'no-store'});
    if (response.status === 401) { location.replace('/'); return; }
    if (!response.ok) throw new Error();
    const report = await response.json();
    if (report === null && !digest) { stamp.textContent = 'Awaiting the first architecture checkpoint.'; return; }
    if (!validMilestones(report?.snapshot, true) || typeof report.digest !== 'string' ||
        !Number.isFinite(Date.parse(report.observed))) throw new Error();
    stamp.textContent = 'Checkpoint · ' + when(report.observed);
    if (report.digest === digest) return;
    const {milestones, next, roadmap} = report.snapshot;
    const labels = {verified:'machine verified', reviewed:'manually reviewed', failed:'evidence failed', pending:'pending'};
    const status = m => m.status ?? (m.verified ? 'reviewed' : 'pending');
    const complete = milestones.filter(m => ['verified', 'reviewed'].includes(status(m))).length;
    field('api-progress').replaceChildren(countedProgress('Completed milestones', complete, milestones.length));
    field('api-next').textContent = next || 'No next check recorded.';
    field('api-evidence').replaceChildren(...milestones.map(m => el('li', m.label + ' · ' + labels[status(m)])));
    renderInventory(roadmap, milestones);
    digest = report.digest;
  } catch { stamp.textContent = 'Architecture checkpoint unavailable.'; }
  finally { setTimeout(refresh, 30000); }
}
refresh();
