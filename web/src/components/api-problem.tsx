"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { ApiError } from "@/lib/api/client";
import { apiErrorCopy, apiValidationCopy } from "@/lib/api-error-copy";
export function ApiProblem({ error }: { error: Error | null }) {
  const { t, locale } = useI18n();
  if (!error) return null;
  const problem = error instanceof ApiError ? error.problem : undefined;
  const hint = problem?.status === 401 ? t.common.unauthorized : "";
  return (
    <div className="error" role="alert">
      <p>{apiErrorCopy(problem, locale)}</p>
      {hint && <p>{hint}</p>}
      {problem?.errors?.map((e, i) => (
        <p key={i}>
          {apiValidationCopy(e, locale)}
        </p>
      ))}
      {problem?.status === 409 && problem.existing_id && (
        <Link
          href={`/analyzer?document=${encodeURIComponent(problem.existing_id)}`}
        >{t.ui.existingDocument}</Link>
      )}
    </div>
  );
}
