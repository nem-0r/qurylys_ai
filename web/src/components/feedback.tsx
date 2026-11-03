import { AlertCircle, FolderOpen, RotateCw } from "lucide-react";
import { ru } from "@/lib/i18n";
import { ApiProblem } from "./api-problem";
import { Button } from "./ui/button";
export function Loading() {
  return (
    <div className="feedback" role="status">
      <span className="spinner" />
      {ru.common.loading}
    </div>
  );
}
export function ErrorState({
  retry,
  error,
}: {
  retry: () => unknown;
  error?: Error | null;
}) {
  return (
    <div className="feedback error" role="alert">
      <AlertCircle size={24} />
      {error ? <ApiProblem error={error} /> : <p>{ru.common.error}</p>}
      <Button variant="outline" onClick={() => retry()}>
        <RotateCw size={16} />
        {ru.common.retry}
      </Button>
    </div>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="feedback empty">
      <FolderOpen size={28} strokeWidth={1.3} />
      <p>{title}</p>
      {children}
    </div>
  );
}
export function PageHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        <p className="muted">{description}</p>
      </div>
      {action}
    </div>
  );
}
