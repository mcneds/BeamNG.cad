import { el, field, when, countedProgress } from './report-ui.js';

let digest;
async function refresh() {
  const stamp = field('checkpoint-date');
  try {
    const response = await fetch('/api/architecture', {cache: 'no-store'});
    if (response.status === 401) { location.replace('/'); return; }
    if (!response.ok) throw new Error();
    const report = await response.json();
    if (!report) { stamp.textContent = 'Awaiting the first architecture checkpoint.'; return; }
    stamp.textContent = 'Checkpoint · ' + when(report.observed);
    if (report.digest === digest) return;
    const {milestones, next} = report.snapshot;
    const labels = {verified:'machine verified', reviewed:'manually reviewed', failed:'evidence failed', pending:'pending'};
    const status = m => m.status ?? (m.verified ? 'reviewed' : 'pending');
    const complete = milestones.filter(m => ['verified', 'reviewed'].includes(status(m))).length;
    field('api-progress').replaceChildren(countedProgress('Completed milestones', complete, milestones.length));
    field('api-next').textContent = next || 'No next check recorded.';
    field('api-evidence').replaceChildren(...milestones.map(m => el('li', m.label + ' · ' + labels[status(m)])));
    digest = report.digest;
  } catch { stamp.textContent = 'Architecture checkpoint unavailable.'; }
  finally { setTimeout(refresh, 30000); }
}
refresh();
