/** Minimal Markdown subset for the static guideline: headings, paragraphs, lists, tables, code, rules.
 *  Produces a plain data model (no HTML strings), so rendering needs no innerHTML. */
export type Inline = { text: string; bold?: boolean; code?: boolean };
export type Block =
  | { kind: "heading"; level: number; id: string; inline: Inline[] }
  | { kind: "paragraph"; inline: Inline[] }
  | { kind: "list"; ordered: boolean; items: Inline[][] }
  | { kind: "table"; head: Inline[][]; rows: Inline[][][] }
  | { kind: "code"; text: string }
  | { kind: "rule" };

export function parseInline(text: string): Inline[] {
  const parts: Inline[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index) });
    const token = match[0];
    parts.push(token.startsWith("**") ? { text: token.slice(2, -2), bold: true } : { text: token.slice(1, -1), code: true });
    last = match.index + token.length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}
const cells = (line: string) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
const slug = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");

export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }
    if (line.startsWith("```")) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith("```")) body.push(lines[i++]);
      i += 1;
      blocks.push({ kind: "code", text: body.join("\n") });
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, id: slug(heading[2]), inline: parseInline(heading[2]) });
      i += 1;
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { blocks.push({ kind: "rule" }); i += 1; continue; }
    if (line.trim().startsWith("|") && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] ?? "")) {
      const head = cells(line).map(parseInline);
      i += 2;
      const rows: Inline[][][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]).map(parseInline));
      blocks.push({ kind: "table", head, rows });
      continue;
    }
    const item = /^\s*(?:([-*])|(\d+)[.)])\s+(.*)$/.exec(line);
    if (item) {
      const ordered = !item[1];
      const items: Inline[][] = [];
      while (i < lines.length) {
        const next = /^\s*(?:([-*])|(\d+)[.)])\s+(.*)$/.exec(lines[i]);
        if (next && !next[1] === ordered) { items.push(parseInline(next[3])); i += 1; }
        else if (next === null && /^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1].push(...parseInline(` ${lines[i].trim()}`)); i += 1; }
        else break;
      }
      blocks.push({ kind: "list", ordered, items });
      continue;
    }
    const paragraph: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*\||\s*(?:[-*]|\d+[.)])\s)/.test(lines[i]) && !/^\s*(-{3,}|\*{3,})\s*$/.test(lines[i])) paragraph.push(lines[i++].trim());
    if (!paragraph.length) { paragraph.push(line.trim()); i += 1; }
    blocks.push({ kind: "paragraph", inline: parseInline(paragraph.join(" ")) });
  }
  return blocks;
}
