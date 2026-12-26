// Every part of the web app the interface layout can hide, rename or move (lib/ui-layout.ts), by area, in its default
// order. A component declares a part by one of these ids (the type below makes a mistyped id fail the type check);
// rules about ids not listed here are ignored and listed on the Customise page. Adding a part here is all it takes to
// make it customisable; a new part shows by default (the layout only keeps what is hidden).

export interface Area {
  /** the id an "order" rule names */
  id: string;
  /** its parts, in their default order */
  parts: readonly string[];
  /** whether its parts can be renamed (menus and tabs; sections and columns keep their own titles) */
  rename: boolean;
  /** whether its parts can be moved */
  order: boolean;
}

const menu = (group: string, paths: string[]): Area => ({
  id: `area:menu.${group}`,
  parts: paths.map((path) => `menu:${path}`),
  rename: true,
  order: true,
});

export const AREAS = {
  menuGroups: {
    id: "area:menu-group",
    parts: ["menu-group:workspace", "menu-group:selling", "menu-group:operations", "menu-group:administration"],
    rename: true,
    order: true,
  },
  workspace: menu("workspace", [
    "/",
    "/projects",
    "/products",
    "/starter-data",
    "/new",
    "/maintenance",
    "/updates",
    "/suggestions",
    "/help",
  ]),
  selling: menu("selling", ["/orders", "/demos", "/subscriptions"]),
  operations: menu("operations", ["/backups", "/github", "/activity"]),
  administration: menu("administration", [
    "/settings",
    "/email-templates",
    "/plugins",
    "/accounts",
    "/teams",
    "/tokens",
    "/support-access",
    "/servers",
    "/customise",
  ]),
  overview: {
    id: "area:overview",
    parts: ["overview:summary", "overview:projects", "overview:attention", "overview:server", "overview:activity"],
    rename: false,
    order: true,
  },
  instanceTabs: {
    id: "area:instance-tab",
    parts: [
      "instance-tab:overview",
      "instance-tab:activity",
      "instance-tab:code",
      "instance-tab:logs",
      "instance-tab:backups",
      "instance-tab:domains",
      "instance-tab:settings",
      "instance-tab:access",
      "instance-tab:mail",
      "instance-tab:shell",
      "instance-tab:tools",
      "instance-tab:upgrade",
    ],
    rename: true,
    order: true,
  },
  projectSettings: {
    id: "area:project-settings",
    parts: [
      "project-settings:general",
      "project-settings:code",
      "project-settings:address",
      "project-settings:pictures",
      "project-settings:automation",
      "project-settings:odoo-updates",
      "project-settings:build-defaults",
      "project-settings:submodules",
      "project-settings:masking",
      "project-settings:resources",
      "project-settings:open-odoo",
      "project-settings:backup-schedule",
      "project-settings:deploy-windows",
      "project-settings:code-checks",
      "project-settings:servers",
      "project-settings:starter-data",
      "project-settings:staging-refresh",
      "project-settings:move",
      "project-settings:odoosh-move",
      "project-settings:odoosh-ssh",
      "project-settings:pr-previews",
      "project-settings:lifetimes",
      "project-settings:github-check",
      "project-settings:repo-guard",
      "project-settings:handoff",
    ],
    rename: false,
    order: true,
  },
  projectColumns: {
    id: "area:column.projects",
    parts: [
      "column:projects.status",
      "column:projects.address",
      "column:projects.deploy",
      "column:projects.branches",
      "column:projects.instances",
    ],
    rename: false,
    order: true,
  },
  portal: {
    id: "area:portal",
    parts: ["portal:passes", "portal:allow", "portal:emergency", "portal:backups", "portal:history"],
    rename: false,
    order: true,
  },
} as const satisfies Record<string, Area>;

export type AreaKey = keyof typeof AREAS;
export type PartId = (typeof AREAS)[AreaKey]["parts"][number];

/** The menu's areas, by group id. */
export const MENU_AREAS: Record<string, Area> = {
  workspace: AREAS.workspace,
  selling: AREAS.selling,
  operations: AREAS.operations,
  administration: AREAS.administration,
};

/** Every id a rule may name: the areas and their parts. */
export const KNOWN: ReadonlySet<string> = new Set(
  Object.values(AREAS).flatMap((area: Area) => [area.id, ...area.parts]),
);

/** The area a part belongs to. */
export function areaOf(id: string): Area | undefined {
  return Object.values(AREAS).find((area: Area) => area.parts.includes(id));
}
