import {validCampaignWork} from "./public/report-contract.js";

export const escapeHtml = value => String(value).replace(/[&<>"']/g, character =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[character]);

export const paragraph = value => "<p>" + escapeHtml(value) + "</p>";
export const section = (heading, body) => "<section><h2>" + escapeHtml(heading) + "</h2>" + body + "</section>";

export function directoryCards(campaigns, areas) {
  const byId = new Map(areas.map(row => [row.id, row]));
  function card(path, title, summary, archived) {
    const link = '<a href="' + escapeHtml(path) + '">' + escapeHtml(title) +
      (archived ? " (archived)" : "") + "</a>";
    return "<section><h2>" + link + "</h2>" + paragraph(summary) + "</section>";
  }
  const primary = campaigns.map(campaign => {
    const row = byId.get(campaign.slug);
    byId.delete(campaign.slug);
    return card("/campaigns/" + campaign.slug + "/", row?.page?.title ?? campaign.name,
      row?.page?.summary ?? campaign.summary, row?.archived);
  });
  const registered = [...byId.values()].map(row => card("/campaigns/areas/" + row.id + "/",
    row.page?.title ?? row.id, row.page?.summary ?? row.goal, row.archived));
  return primary.concat(registered).join("");
}

export function areaSummary(row) {
  const fact = item => paragraph(item.summary) + '<p class="sources">' + escapeHtml(item.source) +
    " · <code>" + escapeHtml(item.revision.slice(0, 12)) + "</code> · " + escapeHtml(item.evidence) + "</p>";
  return paragraph(row.goal) + (row.archived ? paragraph("Archived") : "") +
    section("Checkpoint", row.checkpoint.summary.map(paragraph).join("") +
      '<p><a href="' + escapeHtml(row.checkpoint.url) + '">Read the checkpoint on GitHub</a></p>') +
    (row.implementation ? section("Implementation", fact(row.implementation)) : "") +
    (row.verified.length ? section("Verified results", row.verified.map(fact).join("")) : "") +
    (row.page?.sections ?? []).map(item => section(item.heading, paragraph(item.text))).join("") +
    section("Acceptance", paragraph(row.acceptance));
}

function architectureReport(data, revision) {
  const counts = [["Workflow families", data.families.length], ["Architecture routes", data.routes],
    ["Saved types", data.counts.records], ["Public operations", data.counts.operations],
    ["Python workers", data.counts.workers], ["Operation factories", data.counts.factories],
    ["Public controls", data.catalog.public], ["Planned controls", data.catalog.planned],
    ["Interface controls", data.catalog.interface]];
  const families = data.families.map(row => {
    const inventory = [["Saved types", "records"], ["Operations", "operations"],
      ["Workers", "workers"], ["Factories", "factories"]].filter(([,key]) => row[key].length)
      .map(([label,key]) => '<dt>' + label + '</dt><dd>' + row[key].map(escapeHtml).join(", ") + '</dd>').join("");
    return "<details><summary>" + escapeHtml(row.id) + "</summary>" + paragraph(row.rule) +
      paragraph("Refusal case · " + row.counterexample) + "<dl>" + inventory +
      "<dt>Source owner</dt><dd><code>" + escapeHtml(row.owner) + "</code></dd>" +
      "<dt>Fixture</dt><dd><code>" + escapeHtml(row.fixture) + "</code></dd></dl></details>";
  }).join("");
  return section("Engineering inventory", paragraph((data.revision === revision ? "Shared revision " :
    "Earlier source revision ") + data.revision.slice(0, 12) + " · " + data.date) +
    '<div class="metrics">' + counts.map(([label, value]) => "<div><strong>" + escapeHtml(value) +
      "</strong><small>" + label + "</small></div>").join("") + "</div>" +
    '<p><a href="/campaigns/automation-api/">Open the Automation API milestones</a></p>') +
    section("Historical review", data.results.length ? data.results.map(paragraph).join("") :
      paragraph("No historical landing receipt could be confirmed for this revision.")) +
    section("Workflow families", families);
}

function workflowReport(data) {
  function rows(items) {
    return "<ul>" + items.map(item => "<li>" + (item.pr ?
      '<a href="https://github.com/mcneds/BeamNG.cad/pull/' + item.pr + '">PR #' + item.pr + '</a>' : "Local slice") +
      " · " + escapeHtml(item.state.replaceAll("-", " ")) +
      (item.minutes === null ? "" : " · " + item.minutes + " min from verification to merge") + "</li>").join("") + "</ul>";
  }
  return section("Delivery status", paragraph(data.active + " active · " + data.merged + " merged · " + data.abandoned + " abandoned")) +
    section("Active work", data.queue.length ? rows(data.queue) : paragraph("No active changes in the supplied registry.")) +
    section("Recent landings", data.recent.length ? rows(data.recent) : paragraph("No confirmed merges in the supplied registry."));
}

export function workReport(area, stored, revision) {
  if (!validCampaignWork(stored?.snapshot) || !Number.isFinite(Date.parse(stored.observed))) {
    return paragraph("Awaiting a complete campaign work report.");
  }
  const stale = Date.now() - Date.parse(stored.observed) > 15 * 60 * 1000;
  return '<p class="meta" data-work-observed="' + escapeHtml(stored.observed) + '">' +
    (stale ? "Report overdue. Last complete observation " : "Last observation ") + escapeHtml(stored.observed) + "</p>" +
    (area === "architecture" ? architectureReport(stored.snapshot.architecture, revision) :
      workflowReport(stored.snapshot.workflow));
}
