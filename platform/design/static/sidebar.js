// Renders a project's "group siblings" sidebar nav -- the list of other
// projects in the same category (e.g. the 8 Business Intelligence
// projects), each linking to that project's own real interface.
//
// Single source of truth: reads /design/static/portfolio.json, the exact
// same file build_portfolio_data.py generates for the portal (EATP-027).
// Every project's own FastAPI app already mounts /design from the same
// physical directory (platform/design), so this fetch never crosses ports
// -- it reads the one file on disk the calling project's own server is
// serving. No project hand-writes its sibling list; that hand-writing is
// what desynced it project by project in the first place.
//
// docs/governance/design-system.md: "No project defines its own colors,
// fonts, or chart styling." -- applied here to shared navigation data too.

const CATEGORY_HUE = {
  "enterprise-data-platform": "var(--hue-blue)",
  "business-intelligence": "var(--hue-teal)",
  "advanced-analytics": "var(--hue-green)",
  "artificial-intelligence": "var(--hue-violet)",
};

let _portfolioPromise = null;

function loadPortfolio() {
  if (!_portfolioPromise) {
    _portfolioPromise = fetch("/design/static/portfolio.json").then((r) => r.json());
  }
  return _portfolioPromise;
}

function navItemHtml(sibling, { isActive, dotColor }) {
  const dot = `<span class="dot" style="background:${dotColor}"></span>`;
  if (isActive) {
    return `<div class="nav-item active">${dot}${sibling.name}</div>`;
  }
  if (sibling.has_app) {
    return `<a class="nav-item" href="http://localhost:${sibling.port}/">${dot}${sibling.name}</a>`;
  }
  return `<div class="nav-item disabled" title="${sibling.name} has no browsable interface">${dot}${sibling.name}</div>`;
}

// containerEl: the element to fill with sibling nav items.
// currentProjectId: e.g. "EATP-008" -- rendered as the active, non-clickable item.
export async function renderGroupSidebar(containerEl, currentProjectId) {
  const data = await loadPortfolio();
  const project = data.projects.find((p) => p.id === currentProjectId);
  if (!project) {
    throw new Error(`renderGroupSidebar: ${currentProjectId} is not in portfolio.json`);
  }
  const group = data.groups.find((g) => g.slug === project.category_slug);
  const dotColor = CATEGORY_HUE[project.category_slug] || "var(--hue-blue)";

  const siblings = group.projects
    .map((id) => data.projects.find((p) => p.id === id))
    .filter(Boolean);

  containerEl.innerHTML = siblings
    .map((sib) => navItemHtml(sib, { isActive: sib.id === currentProjectId, dotColor }))
    .join("\n");
}
