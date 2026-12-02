// Updates in the demo (src/sudoo/web/v1/updates.py): a minor release and a major one, so the page shows the class and
// the confirmation. Nothing leaves the browser.

import type { PanelUpdates } from "@/api/updates";
import { ok, route } from "./api";
import { roleInfo, session } from "./state";
import { Problem } from "./util";

const state: PanelUpdates = {
  current: "1.8.2",
  latest: {
    version: "1.9.0",
    class: "minor",
    newer: true,
    notes: "Faster project lists and a clearer Maintenance page.",
    url: "https://example.com/releases/1.9.0",
    checked_at: new Date().toISOString(),
    source: "github",
  },
  planned: null,
  needs_confirmation: false,
  history: [],
  rules: {
    release_source: "github",
    auto_rule: "off",
    auto_major: false,
    default_window: "02:00-04:00",
    default_days: "sat,sun",
    timezone: "UTC",
  },
};

const allowed = () => {
  if (!roleInfo(session.role).permissions.includes("updates.manage"))
    throw new Problem(403, "Only super admins update the panel.");
};

route("GET", "/updates", () => {
  allowed();
  return ok(state);
});
route("POST", "/updates/check", () => {
  allowed();
  if (state.latest) state.latest.checked_at = new Date().toISOString();
  return ok(state);
});
route("POST", "/updates/plan", () => {
  allowed();
  state.needs_confirmation = false;
  return ok(state);
});
