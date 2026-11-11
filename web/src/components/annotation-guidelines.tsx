"use client";
import Link from "next/link";
import { createElement, Fragment } from "react";
import { useQuery } from "@tanstack/react-query";
import { annotationCopy } from "@/lib/annotation-copy";
import { parseMarkdown, type Block, type Inline } from "@/lib/markdown-lite";
import { ErrorState, Loading, PageHeading } from "./feedback";
import { useI18n } from "./i18n-provider";

export const GUIDELINES_URL = "/docs/ANNOTATION_GUIDELINES.md";

function Inlines({ parts }: { parts: Inline[] }) {
  return <>{parts.map((p, i) => p.code ? <code key={i}>{p.text}</code> : p.bold ? <strong key={i}>{p.text}</strong> : <Fragment key={i}>{p.text}</Fragment>)}</>;
}
export function MarkdownBlocks({ blocks }: { blocks: Block[] }) {
  return (
    <>
      {blocks.map((block, i) => {
        switch (block.kind) {
          case "heading": return createElement(`h${Math.min(6, block.level + 1)}`, { key: i, id: block.id }, <Inlines parts={block.inline} />);
          case "paragraph": return <p key={i}><Inlines parts={block.inline} /></p>;
          case "list": {
            const items = block.items.map((item, j) => <li key={j}><Inlines parts={item} /></li>);
            return block.ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
          }
          case "table": return (
            <div key={i} className="table-scroll"><table>
              <thead><tr>{block.head.map((c, j) => <th key={j} scope="col"><Inlines parts={c} /></th>)}</tr></thead>
              <tbody>{block.rows.map((row, r) => <tr key={r}>{row.map((c, j) => <td key={j}><Inlines parts={c} /></td>)}</tr>)}</tbody>
            </table></div>
          );
          case "code": return <pre key={i} className="research-json">{block.text}</pre>;
          case "rule": return <hr key={i} />;
        }
      })}
    </>
  );
}

/** Static guideline (public/docs/ANNOTATION_GUIDELINES.md, copy of docs/ANNOTATION_GUIDELINES.md). */
export function AnnotationGuidelines() {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const doc = useQuery({
    queryKey: ["annotation-guidelines"],
    queryFn: async () => {
      const response = await fetch(GUIDELINES_URL, { cache: "no-store" });
      if (!response.ok) throw new Error(copy.guidelinesFailed);
      return parseMarkdown(await response.text());
    },
    staleTime: Infinity,
  });
  return (
    <>
      <PageHeading title={copy.guidelinesTitle} description="" action={<Link className="button button-outline" href="/research/annotation">{copy.guidelinesBack}</Link>} />
      {doc.isPending ? <Loading /> : doc.isError ? <ErrorState error={doc.error} retry={doc.refetch} /> : (
        <article className="panel ann-guidelines" lang="ru"><MarkdownBlocks blocks={doc.data} /></article>
      )}
    </>
  );
}
