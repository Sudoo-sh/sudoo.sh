// "Ask AI" and the plugins' settings pages in the demo: fictional plugins with sample settings, and a prepared answer
// that arrives after a few seconds. Nothing is sent anywhere.

import type { AskAiQuestion, AskAiState, AskAiUsage, PluginSetting, PluginSettingsPage } from "@/api/types";
import { hex, iso, OPENED, Problem, SECOND } from "./util";

export const HELPER = "com.sudoo.ai-support";
export const MCP = "com.sudoo.mcp";

const setting = (key: string, type: PluginSetting["type"], label: string, label_ar: string, more = {}) => ({
  key,
  type,
  label,
  label_ar,
  description: "",
  description_ar: null,
  choices: [],
  minimum: null,
  maximum: null,
  max_length: type === "secret" ? 4000 : 500,
  required: false,
  editable: true,
  default: null,
  value: null,
  is_set: type === "secret" ? false : null,
  ...more,
});

const PAGES: Record<string, Omit<PluginSettingsPage, "missing" | "ready">> = {
  [HELPER]: {
    id: HELPER,
    name: "AI support",
    settings: [
      setting("model", "string", "Model", "النموذج", {
        description: "The name of the model at your provider.",
        description_ar: "اسم النموذج لدى المزوّد.",
        required: true,
        max_length: 100,
        value: "example-large-1",
      }),
      setting("api_key", "secret", "Provider key", "مفتاح المزوّد", {
        description: "From your own account at the provider, which bills you directly.",
        description_ar: "من حسابك لدى المزوّد، وهو من يحاسبك مباشرة.",
        required: true,
        is_set: true,
      }),
      setting("detail", "choice", "Length of answers", "طول الإجابات", {
        choices: ["short", "normal", "long"],
        default: "normal",
        value: "normal",
      }),
      setting("max_output_tokens", "integer", "Longest answer (tokens)", "أطول إجابة (بالرموز)", {
        minimum: 256,
        maximum: 8192,
        default: 2048,
        value: 2048,
      }),
      setting("suggest_patch", "boolean", "Suggest a change to the code", "اقتراح تغيير في الكود", {
        description: "Shown as text. The panel never applies it.",
        description_ar: "يُعرض كنص، ولا تطبّقه اللوحة أبدًا.",
        default: true,
        value: true,
      }),
    ],
    projects: { all: true, projects: [] },
    hosts: [
      {
        name: "provider",
        host: "api.ai-provider.example",
        port: 443,
        paths: ["/v1/messages"],
        secret: "api_key",
        header: "x-api-key",
        prefix: "",
        changed: false,
        was: null,
        purpose: "Sends the failure, log excerpts and code excerpts to the model",
        purpose_ar: "يرسل سبب الفشل ومقتطفات من السجل والكود إلى النموذج",
        approved: true,
        fingerprint: "demo-1",
      },
    ],
  },
  [MCP]: {
    id: MCP,
    name: "MCP",
    settings: [
      setting("read_only", "boolean", "Read only", "للقراءة فقط", {
        description: "Offer no tool that changes anything, whatever the token allows.",
        description_ar: "لا تُعرض أي أداة تغيّر شيئًا، مهما سمح الرمز.",
        default: true,
        value: true,
      }),
    ],
    projects: { all: false, projects: [] },
    hosts: [],
  },
};

export function settingsPage(id: string, name: string): PluginSettingsPage {
  const page = (PAGES[id] ??= { id, name, settings: [], projects: { all: true, projects: [] }, hosts: [] });
  const missing = page.settings
    .filter((s) => s.required && (s.type === "secret" ? !s.is_set || s.ask_again : s.value === null || s.value === ""))
    .map((s) => s.key);
  return { ...page, missing, ready: !missing.length && page.hosts.every((h) => h.approved) };
}

export function saveSettings(id: string, changes: Record<string, unknown>) {
  const known = PAGES[id]?.settings ?? [];
  const found = Object.entries(changes).map(([key, value]) => {
    const item = known.find((s) => s.key === key);
    if (!item) throw new Problem(400, "This plugin has no such setting.");
    if (item.type === "integer" && value !== null) {
      if (typeof value !== "number" || !Number.isInteger(value))
        throw new Problem(400, `${item.label}: enter a whole number.`);
      if (item.minimum !== null && value < item.minimum)
        throw new Problem(400, `${item.label}: the lowest value is ${item.minimum}.`);
      if (item.maximum !== null && value > item.maximum)
        throw new Problem(400, `${item.label}: the highest value is ${item.maximum}.`);
    }
    return { item, value: value as PluginSetting["value"] };
  });
  for (const { item, value } of found) {
    if (item.type === "secret") Object.assign(item, { is_set: value !== null, ask_again: false });
    else item.value = value ?? item.default;
  }
}

export function setProjects(id: string, chosen: PluginSettingsPage["projects"]) {
  if (PAGES[id]) PAGES[id].projects = { all: chosen.all === true, projects: [...(chosen.projects ?? [])] };
}

export function approveHost(id: string, name: string, approved: boolean) {
  const host = PAGES[id]?.hosts.find((h) => h.name === name);
  if (!host) throw new Problem(400, "This plugin does not declare this address.");
  Object.assign(host, { approved, changed: false, was: null });
}

// ---------------------------------------------------------------- questions

const ANSWERS = {
  en: {
    summary: "The view nile_wms/views/picking_views.xml uses a field that does not exist in this Odoo version.",
    cause:
      'Line 27 of the view shows the field "batch_zone_id" of "stock.picking". That field was added by a module that nile_wms does not depend on, so Odoo reads the view before the field exists and stops.',
    fix: "Add stock_picking_batch to the dependencies in nile_wms/__manifest__.py, then push the branch again. If the field was removed on purpose, delete line 27 of the view instead.",
    view: "The field that Odoo cannot find",
    manifest: "The dependency is missing here",
    line: "Names the file and the line",
  },
  ar: {
    summary: "تستخدم الواجهة nile_wms/views/picking_views.xml حقلًا غير موجود في إصدار Odoo هذا.",
    cause:
      "يعرض السطر 27 من الواجهة الحقل batch_zone_id من stock.picking. هذا الحقل تضيفه وحدة لا تعتمد عليها nile_wms، فيقرأ Odoo الواجهة قبل وجود الحقل ويتوقف.",
    fix: "أضف stock_picking_batch إلى الاعتماديات في nile_wms/__manifest__.py ثم ادفع الفرع من جديد. وإن كان الحقل قد حُذف عمدًا فاحذف السطر 27 من الواجهة.",
    view: "الحقل الذي لا يجده Odoo",
    manifest: "الاعتمادية الناقصة هنا",
    line: "يذكر الملف والسطر",
  },
};

const PATCH =
  "--- a/nile_wms/__manifest__.py\n+++ b/nile_wms/__manifest__.py\n@@ -3,3 +3,3 @@\n" +
  "     'version': '18.0.1.2.0',\n-    'depends': ['stock'],\n+    'depends': ['stock', 'stock_picking_batch'],\n";

const questions: (AskAiQuestion & { began: number })[] = [];
const usage = { questions: 14, input_tokens: 171_400, output_tokens: 18_250 };

const STEP_MS = 2 * SECOND;

/** The question as time goes by: reading, thinking, writing, then the prepared answer. */
function now(question: AskAiQuestion & { began: number }): AskAiQuestion {
  const { began, ...shown } = question;
  if (question.status !== "running") return shown;
  const step = Math.floor((Date.now() - began) / STEP_MS);
  if (step < 3) return { ...shown, step: ["reading", "thinking", "writing"][step]! };
  const text = ANSWERS[question.language];
  usage.input_tokens += 11_840;
  usage.output_tokens += 912;
  Object.assign(question, {
    status: "done",
    finished_at: iso(Date.now()),
    usage: { input_tokens: 11_840, output_tokens: 912 },
    answer: {
      outcome: "found",
      summary: text.summary,
      cause: text.cause,
      fix: text.fix,
      patch: PATCH,
      confidence: "high",
      files: [
        { path: "nile_wms/views/picking_views.xml", line: 27, note: text.view },
        { path: "nile_wms/__manifest__.py", line: 4, note: text.manifest },
      ],
      lines: [{ number: 5, note: text.line }],
    },
  } satisfies Partial<AskAiQuestion>);
  return now(question);
}

type About = { project: string; branch: string; kind: AskAiQuestion["kind"]; target: string };

export function state(about: About, may: boolean, failed: boolean, enabled: boolean, on: boolean): AskAiState {
  const page = settingsPage(HELPER, "AI support");
  const inProject = page.projects.all || page.projects.projects.includes(about.project);
  const reason = !may
    ? "role"
    : !enabled
      ? "off"
      : !on
        ? "no_plugin"
        : !inProject
          ? "project_off"
          : !page.ready
            ? "not_ready"
            : !failed
              ? "not_failed"
              : null;
  const latest = questions.findLast((q) => q.kind === about.kind && q.target === about.target);
  return {
    available: reason === null,
    reason,
    helper: may ? "AI support" : null,
    sent_to: may ? page.hosts.map((h) => h.host) : [],
    latest: may && latest ? now(latest) : null,
  };
}

export function ask(about: About, user: string, question: string, language: string): AskAiQuestion {
  const made = {
    ...about,
    id: hex(24),
    user,
    question,
    language: language === "ar" ? ("ar" as const) : ("en" as const),
    status: "running" as const,
    reason: null,
    step: "reading",
    started_at: new Date().toISOString(),
    finished_at: null,
    began: Date.now(),
  };
  usage.questions += 1;
  questions.push(made);
  return now(made);
}

export function cancel(id: string): AskAiQuestion {
  const found = questions.find((q) => q.id === id);
  if (!found) throw new Problem(404, "There is no such question.");
  if (now(found).status === "running")
    Object.assign(found, { status: "stopped", reason: "cancelled", finished_at: iso(Date.now()) });
  return now(found);
}

export const spent = (questionsLimit: number, tokensLimit: number): AskAiUsage[] => [
  {
    plugin: HELPER,
    name: "AI support",
    month: new Date(OPENED).toISOString().slice(0, 7),
    ...usage,
    tokens: usage.input_tokens + usage.output_tokens,
    questions_limit: questionsLimit,
    tokens_limit: tokensLimit,
  },
];
