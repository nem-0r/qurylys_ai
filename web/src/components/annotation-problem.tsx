"use client";
import { ApiError } from "@/lib/api/client";
import { labelErrorsOf, splitUnitKey } from "@/lib/annotation";
import { annotationCopy, fieldLabel, labelErrorText, type AnnotationCopy } from "@/lib/annotation-copy";
import { ApiProblem } from "./api-problem";
import { useI18n } from "./i18n-provider";

const SLUGS: Record<string, keyof AnnotationCopy> = {
  "not-assigned": "errNotAssigned",
  "assignment-already-submitted": "errAlreadySubmitted",
  "role-taken": "errRoleTaken",
  "annotator-already-assigned": "errSameAnnotator",
  "adjudicator-conflict": "errAdjudicatorConflict",
  "adjudication-basis-changed": "errBasisChanged",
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
  const errors = slug === "invalid-label" && error instanceof ApiError ? Object.entries(labelErrorsOf(error.problem)) : [];
  return (
    <div className="error" role="alert" data-problem={slug}>
      <p>{errors.length ? copy.errFixFields : copy[key]}</p>
      {errors.length > 0 && <ul>{errors.map(([unit, issue]) => {
        const { field, lineKey } = splitUnitKey(unit);
        const label = fieldLabel(copy, field);
        return <li key={unit}>
          <strong>{label === field ? copy.fieldUnknown : label}</strong>
          {/^p[1-9]\d*:r[1-9]\d*$/.test(lineKey) && <> · {copy.lineKey} <code>{lineKey}</code></>}
          {": "}{labelErrorText(copy, issue.code)}
        </li>;
      })}</ul>}
    </div>
  );
}
