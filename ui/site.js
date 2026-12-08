// Who the lab works for and its clusters, from site.env (hub/site_config.py): GET /api/site from the hub, else the copy
// in ui/state.json (ui/serve.sh, no hub), else a one-cluster example. The office draws one floor per cluster.
const FALLBACK = { owner: "PI", pronouns: "they/them", default_cluster: "cluster", theme: "", local: false,
                   clusters: [{ id: "cluster", name: "Cluster", place: "", style: "brick" }] };

async function load() {
  for (const url of ["/api/site", "/ui/state.json"]) {
    try {
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) continue;
      const j = await r.json();
      const site = url === "/api/site" ? j : j.site;
      if (site?.clusters?.length) return site;
      if (site?.owner) return { ...site, clusters: FALLBACK.clusters, default_cluster: FALLBACK.default_cluster };   // no cluster yet: a placeholder floor, the owner kept
    } catch { /* the next source */ }
  }
  return FALLBACK;
}

export const SITE = await load();
// A message the lab's owner wrote (threads store the owner's name as "who").
export const isOwner = (who) => who === SITE.owner;
