"use client";
import { useI18n } from "./i18n-provider";
import { AlertCircle, FolderOpen, RotateCw } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { Button } from "./ui/button";
export function Loading() {
  const { t } = useI18n();
  return (
    <div className="feedback" role="status">
      <span className="spinner" />
      {t.common.loading}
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
  const { t } = useI18n();
  return (
    <div className="feedback error" role="alert">
      <AlertCircle size={24} />
      {error ? <ApiProblem error={error} /> : <p>{t.common.error}</p>}
      <Button variant="outline" onClick={() => retry()}>
        <RotateCw size={16} />
        {t.common.retry}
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
