import Link from "next/link";
import { ApiError } from "@/lib/api/client";
import { ru } from "@/lib/i18n";
export function ApiProblem({ error }: { error: Error | null }) {
  if (!error) return null;
  const problem = error instanceof ApiError ? error.problem : undefined;
  const hint =
    problem?.status === 401
      ? ru.common.unauthorized
      : problem?.status === 413
      ? "Файл слишком большой."
      : problem && [415, 422].includes(problem.status)
        ? "Проверьте PDF и данные запроса."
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
        >
          Открыть существующий документ
        </Link>
      )}
    </div>
  );
}
