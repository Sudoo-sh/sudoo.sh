// The icons of the demo's plugins: our own drawings, for the demo only (on a panel they come from the marketplace).

import assistant from "./icons/assistant.svg";
import autumn from "./icons/autumn.svg";
import chat from "./icons/chat-alerts.svg";
import code from "./icons/code-updates.svg";
import evening from "./icons/evening-glow.svg";
import mailer from "./icons/mailer.svg";
import mcp from "./icons/mcp.svg";
import backups from "./icons/offsite-backups.svg";
import signOn from "./icons/sign-on.svg";
import uptime from "./icons/uptime-board.svg";
import winter from "./icons/winter.svg";

export const PLUGIN_ICONS: Record<string, string> = {
  "com.sudoo.effects-winter": winter,
  "com.sudoo.effects-autumn": autumn,
  "com.sudoo.colours-evening-glow": evening,
  "com.sudoo.slack-alerts": chat,
  "com.sudoo.offsite-backups": backups,
  "com.sudoo.oidc": signOn,
  "com.sudoo.ai-support": assistant,
  "com.sudoo.mcp": mcp,
  "com.examplelabs.uptime-board": uptime,
  "com.examplelabs.gitlab-trigger": code,
  "com.sampleworks.postmark": mailer,
};
