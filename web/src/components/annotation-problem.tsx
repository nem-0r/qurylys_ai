"use client";
import { ApiError } from "@/lib/api/client";
import { annotationCopy, type AnnotationCopy } from "@/lib/annotation-copy";
import { ApiProblem } from "./api-problem";
import { useI18n } from "./i18n-provider";

const SLUGS: Record<string, keyof AnnotationCopy> = {
  "not-assigned": "errNotAssigned",
  "role-taken": "errRoleTaken",
  "annotator-already-assigned": "errSameAnnotator",
  "adjudicator-conflict": "errAdjudicatorConflict",
  "unit-not-disputed": "errNotDisputed",
  "document-type-mismatch": "errTypeMismatch",
  "document-not-inspected": "errNotInspected",
  "invalid-label": "invalidValue",
};
export const problemSlug = (error: unknown): string =>
  error instanceof ApiError ? (error.problem.type?.split(/[/:]/).pop() ?? "") : "";

/** Known annotation protocol errors get localized text; everything else uses the shared problem view. */
export function AnnotationProblem({ error }: { error: unknown }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  if (!error) return null;
  const slug = problemSlug(error);
  const key = SLUGS[slug];
  if (!key) return <ApiProblem error={error instanceof Error ? error : new Error(copy.errGeneric)} />;
  const detail = slug === "invalid-label" && error instanceof ApiError ? error.problem.detail : undefined;
  return (
    <div className="error" role="alert" data-problem={slug}>
      <p>{copy[key]}</p>
      {detail && <p><code>{detail}</code></p>}
    </div>
  );
}
