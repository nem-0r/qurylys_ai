"use client";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { conditionLabel, enumLabel } from "@/lib/enum-label";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { researchApi } from "@/lib/api/research";
import { ANALYSIS_EXPORT_FILES, type AnalysisExportFile, type ResearchAnalysis } from "@/lib/api/research-types";
import { ApiProblem } from "./api-problem";
import { Empty, ErrorState, Loading } from "./feedback";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function analysisMissing(error: unknown) {
  return error instanceof ApiError && error.status === 404 &&
    error.problem.type?.split(/[/:]/).pop() === "analysis-not-found";
}
const cell = (value: string) => value === "" ? "—" : value;

export function ResearchExports({ analysis }: { analysis: ResearchAnalysis }) {
  const { locale } = useI18n();
  const [pending, setPending] = useState<AnalysisExportFile | null>(null);
  const downloading = useRef(false);
  const [error, setError] = useState<Error | null>(null);
  const copy = locale === "kk"
    ? { title: "Нәтижелерді жүктеу", hint: "Сақталған талдау ғана жүктеледі; модель мен есептеу іске қосылмайды. CSV файлдарында аннотацияланған және модель қайтарған мәндер болуы мүмкін.", download: "Жүктеу", pending: "Жүктелуде…", missing: "Бұл талдау үшін жүктелетін файлдар тіркелмеген." }
    : { title: "Скачать результаты", hint: "Загружается сохранённый анализ; модель и расчёты не запускаются. CSV могут содержать размеченные значения и значения из ответов модели.", download: "Скачать", pending: "Загрузка…", missing: "Для этого анализа нет зарегистрированных файлов для скачивания." };
  const files = ANALYSIS_EXPORT_FILES.filter((filename) => analysis.exports?.includes(filename));
  async function download(filename: AnalysisExportFile) {
    if (downloading.current) return;
    downloading.current = true;
    setPending(filename); setError(null);
    try {
      const blob = await researchApi.downloadExport(analysis.run_id, filename, analysis.analysis_run_ids[0]);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `qurylys-${analysis.run_id.replace(/[^a-zA-Z0-9-]/g, "_")}-${filename}`;
      document.body.append(link);
      link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (failure) {
      setError(failure instanceof Error ? failure : new Error("Export download failed"));
    } finally { downloading.current = false; setPending(null); }
  }
  return <section aria-label={copy.title}>
    <h4>{copy.title}</h4><p className="small muted">{copy.hint}</p>
    {!files.length ? <p>{copy.missing}</p> : <div className="research-controls">
      {files.map((filename) => <Button key={filename} variant="outline" disabled={pending !== null} onClick={() => void download(filename)}>
        {pending === filename ? copy.pending : copy.download} {filename}
      </Button>)}
    </div>}
    <ApiProblem error={error} />
  </section>;
}

/** Only persisted rows: no accuracy, inference, aggregation or rounding in the browser. */
export function ResearchAnalysisResults({ analysis }: { analysis: ResearchAnalysis }) {
  const { t } = useI18n();
  const fieldLabel = (field: string) => field === "__macro__" ? t.ui.macro : (enumLabel(t.fields, field, t.ui.unknownField));
  const decisions: Record<string, string> = {
    supported: t.ui.supported, contradicted: t.ui.contradicted,
    not_supported: t.ui.notSupported, pilot_not_confirmatory: t.ui.pilotDecision,
  };
  const [selectedVariant, setVariant] = useState("ALL");
  const [selectedField, setField] = useState("__macro__");
  const [showAdditional, setShowAdditional] = useState(false);
  const [selectedFamily, setFamily] = useState("");
  const family = showAdditional ? selectedFamily : "primary";
  const families = { primary: t.ui.primary, secondary: t.ui.secondary, exploratory: t.ui.exploratory, sensitivity: t.ui.sensitivity };
  const rows = [...analysis.condition_accuracy, ...analysis.contrasts];
  const variants = [...new Set([...analysis.variants, ...rows.map((row) => row.analysis_variant)])].filter((value) => showAdditional || !value.endsWith("_BOQ5"));
  const variant = variants.includes(selectedVariant) ? selectedVariant : variants[0] ?? "";
  const variantRows = rows.filter((row) => row.analysis_variant === variant);
  const fields = [...new Set(variantRows.map((row) => row.field_name))];
  const field = fields.includes(selectedField) ? selectedField : fields[0] ?? "";
  const docTypes = [...new Set(variantRows.map((row) => row.doc_type))];
  return <>
    <p><Badge tone={analysis.is_pilot ? "warning" : "info"}>{analysis.is_pilot ? t.ui.pilotBadge : t.enums.runKind.final}</Badge> <span>{analysis.label}</span></p>
    {analysis.is_pilot && <p className="dataset-note">{t.ui.pilotHint}</p>}
    <p className="small muted">{t.ui.persistedHint}</p>
    <dl className="config-grid">
      {Object.entries({ "Run ID": analysis.run_id, "Analysis IDs": analysis.analysis_run_ids.join(", "), "Scoring version": analysis.scoring_version, "Analysis plan SHA-256": analysis.analysis_plan_sha256, "Code commit": analysis.code_commit }).map(([label, value]) => <div key={label}><dt>{t.researchFacts[label as keyof typeof t.researchFacts] ?? label}</dt><dd><code>{value ?? "—"}</code></dd></div>)}
      <div><dt>{t.ui.created}</dt><dd><DisplayDate value={analysis.created_at} /></dd></div>
    </dl>
    <p className="small muted">{t.ui.primaryContrastsHint}</p>
    <label><input id="analysis-additional" type="checkbox" checked={showAdditional} onChange={(event) => { setShowAdditional(event.target.checked); setVariant("ALL"); setFamily(""); }} /> {t.ui.additionalAnalyses}</label>
    <div className="research-controls">
      <label>{t.ui.analysisVariant}<select id="analysis-variant" name="analysis-variant" value={variant} onChange={(event) => { setVariant(event.target.value); setFamily(event.target.value.endsWith("_BOQ5") ? "sensitivity" : ""); }}>{variants.map((value) => <option key={value} value={value}>{enumLabel(t.enums.analysisVariant, value, t.ui.unknownVariant)}</option>)}</select></label>
      <label>{t.ui.analysisField}<select id="analysis-field" name="analysis-field" value={field} onChange={(event) => setField(event.target.value)}>{fields.map((value) => <option key={value} value={value}>{fieldLabel(value)}</option>)}</select></label>
      {showAdditional && <label>{t.ui.contrastFamily}<select id="analysis-family" name="analysis-family" value={family} onChange={(event) => setFamily(event.target.value)}>
        <option value="">{t.ui.allFamilies}</option>{Object.entries(families).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>}
    </div>
    {!rows.length && <Empty title={t.ui.noAnalysisRows} />}
    {docTypes.map((docType) => {
      const accuracy = analysis.condition_accuracy.filter((row) => row.analysis_variant === variant && row.doc_type === docType && row.field_name === field);
      const contrasts = analysis.contrasts.filter((row) => row.analysis_variant === variant && row.doc_type === docType && row.field_name === field && (!family || row.family === family));
      return <section key={docType} className="research-analysis-stratum" aria-label={enumLabel({ contract: t.ui.contracts, boq: t.ui.boqs }, docType, t.ui.unknownDocType)}>
        <h4>{enumLabel({ contract: t.ui.contracts, boq: t.ui.boqs }, docType, t.ui.unknownDocType)} · {enumLabel(t.enums.analysisVariant, variant, t.ui.unknownVariant)} · {fieldLabel(field)}</h4>
        {variant.endsWith("_BOQ5") && <p className="dataset-note"><Badge tone="warning">{t.ui.withoutDescription}</Badge> {t.ui.sensitivityHint}</p>}
        <div className="table-scroll" role="region" aria-label={`${t.ui.accuracy}: ${enumLabel({ contract: t.ui.contracts, boq: t.ui.boqs }, docType, t.ui.unknownDocType)}`} tabIndex={0}><table>
          <caption>{t.ui.accuracyCaption}</caption>
          <thead><tr>{[t.ui.condition, t.ui.nDocs, t.ui.accuracy, t.ui.ciLow, t.ui.ciHigh].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{accuracy.map((row, i) => <tr key={i} className={variant.endsWith("_BOQ5") ? "research-sensitivity-row" : undefined}>{[conditionLabel(row.condition, t), row.n_docs, row.accuracy, row.ci_low, row.ci_high].map((value, i) => <td key={i}>{cell(value)}</td>)}</tr>)}</tbody>
        </table></div>
        {!accuracy.length && <p>{t.ui.noAccuracy}</p>}
        <div className="table-scroll" role="region" aria-label={`${t.ui.contrasts}: ${enumLabel({ contract: t.ui.contracts, boq: t.ui.boqs }, docType, t.ui.unknownDocType)}`} tabIndex={0}><table>
          <caption>{t.ui.contrastsCaption}</caption>
          <thead><tr>{[t.ui.contrast, t.ui.family, t.ui.nDocs, t.ui.effectPp, t.ui.lowPp, t.ui.highPp, "p bootstrap", "p Holm", t.ui.serverDecision].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{contrasts.map((row, i) => <tr key={i} className={row.family === "sensitivity" ? "research-sensitivity-row" : undefined}>{[`${row.contrast_id} · ${enumLabel(t.enums.contrast, row.contrast_id, t.ui.contrast)}`, enumLabel(families, row.family, t.ui.unknownCategory), row.n_docs, row.estimate_pp, row.ci_low_pp, row.ci_high_pp, row.p_boot, row.p_holm ?? row.p_holm_exploratory ?? "", analysis.is_pilot && row.decision ? decisions.pilot_not_confirmatory : (row.decision === "" ? "" : enumLabel(decisions, row.decision, t.ui.unknownResult))].map((value, i) => <td key={i}>{cell(value)}{i === 0 && row.family === "sensitivity" && <> <Badge tone="warning">{t.ui.withoutDescription}</Badge></>}</td>)}</tr>)}</tbody>
        </table></div>
        {!contrasts.length && <p>{t.ui.noContrasts}</p>}
      </section>;
    })}
    <ResearchExports analysis={analysis} />
    <details className="prediction-inspector"><summary>{t.ui.fullAnalysis}</summary><pre className="research-json">{JSON.stringify(analysis, null, 2)}</pre></details>
  </>;
}

export function ResearchAnalysisPanel({ runId }: { runId: string }) {
  const { t } = useI18n();
  const query = useQuery({ queryKey: ["research-analysis", runId], queryFn: () => researchApi.analysis(runId), retry: false });
  return <section className="research-analysis" aria-label={t.ui.analysisResults}>
    <div className="panel-toolbar"><h3>{t.ui.analysisResults}</h3><Button variant="ghost" disabled={query.isFetching} onClick={() => query.refetch()}>{t.ui.refreshAnalysis}</Button></div>
    {query.isPending ? <Loading /> : query.isError ? analysisMissing(query.error) ? <Empty title={t.ui.analysisNotRun}>
      <p>{USE_MOCKS ? t.ui.noMockAccuracy : t.ui.analyzeHint}</p>
      <p>{t.ui.executionNotAccuracy}</p>
    </Empty> : <ErrorState error={query.error} retry={query.refetch} /> : query.data.run_id !== runId ? <p role="alert" className="error">{t.ui.wrongAnalysis}</p> : <ResearchAnalysisResults key={`${runId}:${query.data.analysis_run_ids.join(":")}`} analysis={query.data} />}
  </section>;
}
