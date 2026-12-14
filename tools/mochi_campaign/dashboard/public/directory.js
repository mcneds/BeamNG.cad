// Preserve report links shared before campaigns had individual pages.
if (location.hash && ["/", "/campaigns/"].includes(location.pathname)) {
  const campaign = location.hash === '#api-label' || location.hash === '#api-progress' ? 'automation-api' : 'mochi';
  location.replace('/campaigns/' + campaign + '/' + location.hash);
}

const registry = document.querySelector("[data-registry-revision]");
const work = document.querySelector("[data-work-digest]");
const registryStatus = document.querySelector("[data-registry-observed]");
const workStatus = document.querySelector("[data-work-observed]");
const overdue = 15 * 60 * 1000;
function updateFreshness() {
  const observed = registryStatus?.dataset.registryObserved;
  if (observed) registryStatus.textContent = Date.now() - Date.parse(observed) > overdue ?
    "Campaign registry overdue. Showing the last synchronized revision." : "";
  const published = workStatus?.dataset.workObserved;
  if (published) workStatus.textContent = (Date.now() - Date.parse(published) > overdue ?
    "Report overdue. Last complete observation " : "Last observation ") + published;
}
async function checkDirectory() {
  if (document.hidden) return;
  try {
    const inspecting = document.querySelector("main details[open]");
    const response = await fetch("/api/campaigns", {cache:"no-store"});
    if (response.status === 401) { location.replace("/"); return; }
    if (response.ok) {
      const {revision} = await response.json();
      if (/^[a-f0-9]{40}$/.test(revision)) {
        if (revision !== registry.dataset.registryRevision) {
          if (!inspecting) { location.reload(); return; }
        } else {
          const observed = response.headers.get("X-Registry-Observed");
          if (registryStatus && Number.isFinite(Date.parse(observed))) registryStatus.dataset.registryObserved = observed;
        }
      }
    }
    if (work) {
      const current = await fetch("/api/campaign-work/revision", {cache:"no-store"});
      if (current.ok) {
        const {digest} = await current.json();
        if (/^[a-f0-9]{64}$/.test(digest)) {
          if (digest !== work.dataset.workDigest) {
            if (!inspecting) location.reload();
          } else {
            const observed = current.headers.get("X-Campaign-Work-Observed");
            if (workStatus && Number.isFinite(Date.parse(observed))) workStatus.dataset.workObserved = observed;
          }
        }
      }
    }
  } catch {
    return;
  } finally {
    updateFreshness();
  }
}
if (registry) {
  setInterval(checkDirectory, 60000);
  document.addEventListener("visibilitychange", checkDirectory);
}
