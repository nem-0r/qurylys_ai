import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { DisplayDate } from "./display-date";
import { LocalePreview } from "./i18n-provider";

const dateProperty = /(?:_at|^timestamp$|^date$)/;
function audit(source: string, filename: string): string[] {
  const file = ts.createSourceFile(filename, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const violations: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isNewExpression(node) && node.expression.getText(file) === "Date") violations.push("component-local Date");
    if (ts.isPropertyAccessExpression(node) && /^toLocale(?:Date|Time)String$/.test(node.name.text)) violations.push("component-local date format");
    // Date props belong in DisplayDate/formatter calls, never directly in JSX text,
    // slices, templates, or generic facts maps. ISO attributes and form values are valid.
    if (ts.isJsxExpression(node) && node.expression && (!ts.isJsxAttribute(node.parent) || node.parent.name.getText(file) === "values")) {
      const inspect = (child: ts.Node) => {
        if (ts.isBinaryExpression(child) && [ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(child.operatorToken.kind)) { inspect(child.right); return; }
        if (ts.isConditionalExpression(child)) { inspect(child.whenTrue); inspect(child.whenFalse); return; }
        if (ts.isCallExpression(child)) return; // Shared formatters and raw JSON diagnostics.
        if (ts.isJsxElement(child) || ts.isJsxSelfClosingElement(child)) return;
        if (ts.isPropertyAccessExpression(child) && dateProperty.test(child.name.text)) violations.push(child.getText(file));
        ts.forEachChild(child, inspect);
      };
      inspect(node.expression);
      if (/\.(?:\w+_at|timestamp)\s*\.(?:slice|split|substring)\(/.test(node.expression.getText(file))) violations.push("ISO slicing");
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return violations;
}

describe("shared date rendering", () => {
  it.each(["ru", "kk"] as const)("preserves ISO attributes and renders Almaty time in %s", (locale) => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(DisplayDate, { value: "2026-11-06T19:04:00Z" })));
    expect(html).toBe('<time dateTime="2026-11-06T19:04:00Z" title="2026-11-06T19:04:00Z">07.11.2026 00:04</time>');
  });
  it("guards every component and route against raw ISO presentation", () => {
    const failures: string[] = [];
    for (const dir of ["../components/", "../app/"]) {
      const root = fileURLToPath(new URL(dir, import.meta.url));
      for (const path of readdirSync(root, { recursive: true }).filter((name) => String(name).endsWith(".tsx"))) {
        const filename = `${root}/${path}`;
        for (const issue of audit(readFileSync(filename, "utf8"), filename)) failures.push(`${path}: ${issue}`);
      }
    }
    expect(failures).toEqual([]);
  });
  it("detects the original date regressions", () => {
    for (const source of ['<td>{project.created_at}</td>', '<td>{new Date(project.created_at).toLocaleDateString(locale)}</td>', '<option>{row.created_at.slice(0, 16).replace("T", " ")}</option>', '<Facts values={{ "Frozen at": e.frozen_at }} />'])
      expect(audit(source, "regression.tsx").length).toBeGreaterThan(0);
  });
});
