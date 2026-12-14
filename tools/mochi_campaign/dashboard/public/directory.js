// Preserve report links shared before campaigns had individual pages.
if (location.hash && ["/", "/campaigns/"].includes(location.pathname)) {
  const campaign = location.hash === '#api-label' || location.hash === '#api-progress' ? 'automation-api' : 'mochi';
  location.replace('/campaigns/' + campaign + '/' + location.hash);
}

const registry = document.querySelector("[data-registry-revision]");
const work = document.querySelector("[data-work-digest]");
async function checkDirectory() {
  if (document.hidden || document.querySelector("main details[open]")) return;
  try {
    const response = await fetch("/api/campaigns", {cache:"no-store"});
    if (response.status === 401) { location.replace("/"); return; }
    if (response.ok) {
      const {revision} = await response.json();
      if (/^[a-f0-9]{40}$/.test(revision) && revision !== registry.dataset.registryRevision) {
        location.reload();
        return;
      }
    }
    if (work) {
      const current = await fetch("/api/campaign-work/revision", {cache:"no-store"});
      if (current.ok) {
        const {digest} = await current.json();
        if (/^[a-f0-9]{64}$/.test(digest) && digest !== work.dataset.workDigest) location.reload();
      }
    }
  } catch {
    return;
  }
}
if (registry) {
  setInterval(checkDirectory, 60000);
  document.addEventListener("visibilitychange", checkDirectory);
}
