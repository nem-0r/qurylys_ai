"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { ApiError } from "@/lib/api/client";
export function ApiProblem({ error }: { error: Error | null }) {
  const { t } = useI18n();
  if (!error) return null;
  const problem = error instanceof ApiError ? error.problem : undefined;
  const hint =
    problem?.status === 401
      ? t.common.unauthorized
      : problem?.status === 413
      ? t.ui.fileTooLarge
      : problem && [415, 422].includes(problem.status)
        ? t.ui.checkRequest
        : "";
  return (
    <div className="error" role="alert">
      <p>{error.message}</p>
      {hint && <p>{hint}</p>}
      {problem?.errors?.map((e, i) => (
        <p key={i}>
          {e.loc.join(" · ")}: {e.msg}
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
