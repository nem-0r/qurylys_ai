"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { ExtractedField } from "@/lib/api/types";
import { findingCopy, findingRuleLabel } from "@/lib/finding-copy";
import { useI18n } from "./i18n-provider";
import { ErrorState, Loading } from "./feedback";

export function FieldValidationFindings({ projectId, field }: { projectId: string; field: ExtractedField }) {
  const { locale } = useI18n();
  // Share a complete latest snapshot among field cards. The validation list has a separate page cache.
  const query = useQuery({ queryKey: ["findings", projectId], queryFn: ({ signal }) => api.findings(projectId, signal) });
  const title = locale === "kk" ? "Тексеру себептері" : "Причины проверки";
  const findings = query.data?.items.filter((finding) => finding.affected_field_ids.includes(field.id)) ?? [];
  return <section className={`field-validation-reasons field-validation-${field.validation_status}`} aria-label={title}>
    <h4>{title}</h4>
    {query.isPending ? <Loading /> : query.isError ? <ErrorState error={query.error} retry={query.refetch} /> : findings.length ? (
      <ul>{findings.map((finding) => <li key={finding.id}>
        <Link className="text-link" href={`/validation?${new URLSearchParams({ project: projectId, finding: finding.id })}`}>
          {findingRuleLabel(finding.rule_id, locale)}
        </Link>
        <p>{findingCopy(finding, locale).text}</p>
      </li>)}</ul>
    ) : <p>{locale === "kk" ? "Бұл өріске байланысты ескерту табылмады." : "Связанное с этим полем замечание не найдено."} <Link className="text-link" href={`/validation?${new URLSearchParams({ project: projectId })}`}>{locale === "kk" ? "Тексеруді ашу" : "Открыть проверку"}</Link></p>}
  </section>;
}
