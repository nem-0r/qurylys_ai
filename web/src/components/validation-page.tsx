"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Info, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api/client";
import { FINDING_CATEGORIES, type FieldKey } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { Badge } from "./ui/badge";
export function ValidationPage() {
  const workspace = useWorkspace();
  const query = useQuery({
    queryKey: ["findings", workspace.projectId],
    queryFn: () => api.findings(workspace.projectId),
    enabled: !!workspace.projectId,
  });
  return (
    <>
      <PageHeading
        title={ru.validation.title}
        description={ru.validation.subtitle}
      />
      <div className="notice">
        <Info size={18} />
        {ru.validation.note}
      </div>
      {workspace.isPending ? (
        <Loading />
      ) : workspace.isError ? (
        <ErrorState retry={workspace.refetch} />
      ) : !workspace.projectId ? (
        <Empty title={ru.common.noProject} />
      ) : query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState retry={query.refetch} error={query.error} />
      ) : (
        <div className="findings-groups">
          {FINDING_CATEGORIES.map((category) => {
            const findings = query.data.filter((f) => f.category === category);
            return (
              <section key={category} className="panel">
                <div className="panel-toolbar">
                  <h2>{ru.validation.categories[category]}</h2>
                  <span className="count">{findings.length.toLocaleString("ru-RU")}</span>
                </div>
                {!findings.length ? (
                  <div className="quiet-empty">
                    <ShieldCheck size={16} />
                    {ru.validation.empty}
                  </div>
                ) : (
                  findings.map((finding) => (
                    <article key={finding.id} className="finding">
                      <div className="finding-top">
                        <Badge
                          tone={
                            finding.severity === "critical"
                              ? "danger"
                              : finding.severity === "warning"
                                ? "warning"
                                : "info"
                          }
                        >
                          {ru.validation.severity[finding.severity]}
                        </Badge>
                        <span className="small muted">
                          {ru.validation[finding.review_status]}
                        </span>
                      </div>
                      <p>{finding.explanation}</p>
                      <dl>
                        <div>
                          <dt>{ru.validation.affected}</dt>
                          <dd>
                            {finding.field_ids
                              .map((key) => ru.fields[key as FieldKey] ?? key)
                              .join(", ")}
                          </dd>
                        </div>
                        <div>
                          <dt>{ru.validation.provenance}</dt>
                          <dd>
                            <code>{finding.provenance}</code>
                          </dd>
                        </div>
                      </dl>
                      <Link
                        className="text-link"
                        href={`/analyzer?document=${finding.document_id}&field=${finding.field_ids[0] ?? ""}`}
                      >
                        {ru.validation.evidence}
                        <ArrowUpRight size={14} />
                      </Link>
                    </article>
                  ))
                )}
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
