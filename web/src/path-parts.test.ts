// Every value the web app puts into the path of an address is encoded (lib/path-part.ts): the addresses written in the
// source, for the API and for the panel's own pages, are read with a parser, and one with a bare value fails here,
// with its file and line. What follows "?" is a query, not a path, and is not looked at.

import { parseSync } from "rolldown/utils";
import { describe, expect, it } from "vitest";

const sources = import.meta.glob<string>("./**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
const files = Object.keys(sources).filter((file) => !/\.test\.tsx?$|^\.\/(demo|test)\//.test(file));

/** The functions whose answer may stand in a path. */
const ENCODERS = new Set(["pathPart", "pathParts", "partOfAddress", "encodeURIComponent", "enc"]);

interface Node {
  type: string;
  start: number;
  [key: string]: unknown;
}
const isNode = (value: unknown): value is Node =>
  typeof value === "object" && value !== null && typeof (value as Node).type === "string";

/** Whether a value may stand in a path as it is: encoded, or one of the texts written there. */
function plain(node: Node): boolean {
  if (node.type === "Literal") return true;
  if (node.type === "TemplateLiteral") return bare(node, true).length === 0;
  if (node.type === "CallExpression") return ENCODERS.has(String((node.callee as Node).name));
  if (node.type === "ConditionalExpression") return plain(node.consequent as Node) && plain(node.alternate as Node);
  return false;
}

/** The bare values in the path of a template: `inside` for one that continues a path. A value at the very start is a
 *  path made elsewhere (`${base}/settings`), and is checked where it is made. */
function bare(template: Node, inside = false): Node[] {
  const texts = (template.quasis as Node[]).map((quasi) => (quasi.value as { cooked: string }).cooked);
  const values = template.expressions as Node[];
  const first = texts[0]!;
  // `${base}/hosts/...`, `${path(id)}/${what}`; "shop/main" (`${project}/${branch}`) is a text, not an address
  const continues =
    first === "" &&
    values.length > 0 &&
    (/^\/[a-z]/.test(texts[1]!) ||
      (texts[1]!.startsWith("/") &&
        !texts[1]!.startsWith("//") &&
        (values[0]!.type === "CallExpression" || /^(base|path|url)$/i.test(String(values[0]!.name)))));
  if (!inside && !continues && !(first.startsWith("/") && !first.startsWith("//"))) return [];
  const found: Node[] = [];
  for (const [index, value] of values.entries()) {
    if (/[?#]/.test(texts[index]!)) break;
    if (index === 0 && continues && !inside) continue;
    if (index === 0 && first === "/api/v1") continue; // the whole path of a call (api/client.ts)
    if (!plain(value)) found.push(value);
  }
  return found;
}

/** The parts of `a + b + c`, in order. */
const summands = (node: Node): Node[] =>
  node.type === "BinaryExpression" && node.operator === "+"
    ? [...summands(node.left as Node), ...summands(node.right as Node)]
    : [node];

/** The bare values in the paths of `source`, as they are written there. */
function bareValues(source: string, file = "a.tsx"): string[] {
  const { program, errors } = parseSync(file, source);
  if (errors.length) throw new Error(`${file}: ${errors[0]!.message}`);
  const found: string[] = [];
  const text = (node: Node) => source.slice(node.start, node.end as number);
  const line = (node: Node) => source.slice(0, node.start).split("\n").length;
  const visit = (node: Node) => {
    if (node.type === "TemplateLiteral") for (const value of bare(node)) found.push(`${line(value)}: ${text(value)}`);
    // "/instances/" + name + "/x"
    if (node.type === "BinaryExpression" && node.operator === "+") {
      const parts = summands(node);
      const first = parts[0]!;
      if (first.type === "Literal" && /^\/(?!\/)/.test(String(first.value)))
        for (const part of parts.slice(1)) {
          if (parts.slice(0, parts.indexOf(part)).some((p) => p.type === "Literal" && /[?#]/.test(String(p.value))))
            break;
          if (!plain(part)) found.push(`${line(part)}: ${text(part)}`);
        }
      parts.forEach(visit);
      return;
    }
    for (const child of Object.values(node))
      for (const item of Array.isArray(child) ? child : [child]) if (isNode(item)) visit(item);
  };
  visit(program as unknown as Node);
  return found;
}

describe("the values in the addresses of the web app", () => {
  it("are found where they are bare", () => {
    expect(bareValues("api.put(`/projects/${project.id}/x`)")).toEqual(["1: project.id"]);
    expect(bareValues("fetch(`/api/v1/instances/${name}/x`)")).toEqual(["1: name"]);
    expect(bareValues("const path = `/i/${pathPart(a)}${b ? `/${b}` : ''}`")).toEqual(["1: b ? `/${b}` : ''", "1: b"]);
    expect(bareValues("api.get(`${base}/hosts/${name}`)")).toEqual(["1: name"]);
    expect(bareValues("api.get('/instances/' + name)")).toEqual(["1: name"]);
    expect(bareValues("api.get('/' + kind + '/x/' + id + '?q=' + q)")).toEqual(["1: kind", "1: id"]);
  });
  it("are accepted where they are encoded, written there, or in the query", () => {
    expect(
      bareValues("`/projects/${pathPart(id)}/branches/${pathParts(branch)}/${on ? 'enable' : 'disable'}`"),
    ).toEqual([]);
    expect(bareValues("`/i/${pathPart(a)}${b ? `/${pathPart(b)}` : ''}?${query}`")).toEqual([]);
    expect(bareValues("`${base}/settings`; `${a} / ${b}`; `https://example.com/${a}`")).toEqual([]);
  });
  it.each(files)("%s", (file) => {
    expect(bareValues(sources[file]!, file)).toEqual([]);
  });
});
