"use client";
import Link from "next/link";
import { ArrowRight, FileUp, ScanLine, ShieldCheck } from "lucide-react";
import { ru } from "@/lib/i18n";
import { useWorkspace } from "./providers";
import { DocumentsList } from "./documents-list";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Button } from "./ui/button";
const icons = [FileUp, ScanLine, ShieldCheck];
export function DashboardPage() {
  const workspace = useWorkspace();
  return (
    <>
      <PageHeading
        eyebrow={ru.brand}
        title={ru.dashboard.title}
        description={ru.dashboard.subtitle}
        action={
          <Button asChild>
            <Link href="/projects">
              {ru.dashboard.start}
              <ArrowRight size={16} />
            </Link>
          </Button>
        }
      />
      <section className="intro-panel">
        <div className="eyebrow">{ru.dashboard.flow}</div>
        <h2>{ru.dashboard.intro}</h2>
        <div className="workflow">
          {ru.dashboard.steps.map((step, index) => {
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
        <h2>{ru.dashboard.recent}</h2>
        {workspace.projectId && (
          <Link className="text-link" href={`/projects/${workspace.projectId}`}>
            {ru.projects.workspace}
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
        <Empty title={ru.common.noProject} />
      )}
      <div className="notice">
        <ShieldCheck size={18} />
        {ru.dashboard.note}
      </div>
    </>
  );
}
