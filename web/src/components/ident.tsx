import type { ReactNode } from "react";

/** Identifier (guideline version, line key, field code) shown verbatim: ASCII hyphen-minus stays U+002D,
 * never an en dash. Ligatures and hyphenation are disabled in CSS (`.ident`) so "ag-1" cannot look like "ag–1". */
export function Ident({ value, children }: { value: string; children?: ReactNode }) {
  return <code className="ident" translate="no">{children ?? value}</code>;
}
