"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { ArrowRight, FileUp, ScanLine, ShieldCheck } from "lucide-react";
import { useWorkspace } from "./providers";
import { DocumentsList } from "./documents-list";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
const icons = [FileUp, ScanLine, ShieldCheck];
export function DashboardPage() {
  const { t } = useI18n();
  const workspace = useWorkspace();
  return (
    <>
      <PageHeading
        eyebrow={t.brand}
        title={t.dashboard.title}
        description={t.dashboard.subtitle}
        action={
          <Button asChild>
            <Link href="/projects">
              {t.dashboard.start}
              <ArrowRight size={16} />
            </Link>
          </Button>
        }
      />
      <section className="intro-panel">
        <div className="eyebrow">{t.dashboard.flow}</div>
        <h2>{t.dashboard.intro}</h2>
        <div className="workflow">
          {t.dashboard.steps.map((step, index) => {
            const Icon = icons[index];
            return (
              <Link
                key={step}
                href={["/projects", "/analyzer", "/validation"][index]}
              >
                <span className="step-number">0{index + 1}</span>
                <Icon size={21} strokeWidth={1.5} />
                <span>{step}</span>
                <ArrowRight size={16} />
              </Link>
            );
          })}
        </div>
      </section>
      <div className="section-heading">
        <h2>{t.dashboard.recent}</h2>
        {workspace.projectId && (
          <Link className="text-link" href={`/projects/${workspace.projectId}`}>
            {t.projects.workspace}
            <ArrowRight size={15} />
          </Link>
        )}
      </div>
      {workspace.isPending ? (
        <Loading />
      ) : workspace.isError ? (
        <ErrorState retry={workspace.refetch} />
      ) : workspace.projectId ? (
        <DocumentsList projectId={workspace.projectId} />
      ) : (
        <Empty title={t.common.noProject} />
      )}
      <div className="notice">
        <ShieldCheck size={18} />
        {t.dashboard.note}
      </div>
    </>
  );
}
