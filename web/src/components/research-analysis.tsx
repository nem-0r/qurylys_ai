"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { researchApi } from "@/lib/api/research";
import type { ResearchAnalysis } from "@/lib/api/research-types";
import { ru } from "@/lib/i18n";
import { Empty, ErrorState, Loading } from "./feedback";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function analysisMissing(error: unknown) {
  return error instanceof ApiError && error.status === 404 &&
    error.problem.type?.split(/[/:]/).pop() === "analysis-not-found";
}
const cell = (value: string) => value === "" ? "—" : value;
const fieldLabel = (field: string) => field === "__macro__" ? "Среднее по основным полям" : (ru.fields[field as keyof typeof ru.fields] ?? field);
const decisions: Record<string, string> = {
  supported: "Гипотеза поддержана", contradicted: "Противоположный эффект",
  not_supported: "Гипотеза не поддержана", pilot_not_confirmatory: "Pilot: не подтверждающий анализ",
};

/** Only persisted rows: no accuracy, inference, aggregation or rounding in the browser. */
export function ResearchAnalysisResults({ analysis }: { analysis: ResearchAnalysis }) {
  const [selectedVariant, setVariant] = useState("ALL");
  const [selectedField, setField] = useState("__macro__");
  const [family, setFamily] = useState("primary");
  const rows = [...analysis.condition_accuracy, ...analysis.contrasts];
  const variants = [...new Set([...analysis.variants, ...rows.map((row) => row.analysis_variant)])];
  const variant = variants.includes(selectedVariant) ? selectedVariant : variants[0] ?? "";
  const variantRows = rows.filter((row) => row.analysis_variant === variant);
  const fields = [...new Set(variantRows.map((row) => row.field_name))];
  const field = fields.includes(selectedField) ? selectedField : fields[0] ?? "";
  const docTypes = [...new Set(variantRows.map((row) => row.doc_type))];
  return <>
    <p><Badge tone={analysis.is_pilot ? "warning" : "info"}>{analysis.is_pilot ? "PILOT · не подтверждающий анализ" : "FINAL"}</Badge> <span>{analysis.label}</span></p>
    {analysis.is_pilot && <p className="dataset-note">Pilot предназначен для проверки процедуры. Эти результаты не подтверждают исследовательские гипотезы.</p>}
    <p className="small muted">Сохранённые результаты сервера. Договоры и сметы показаны отдельно. ALL включает инфраструктурные ошибки; EXCL_INFRA исключает их. Доли и интервалы точности указаны от 0 до 1; эффекты — в процентных пунктах. Пустые значения обозначены «—».</p>
    <dl className="config-grid">
      {Object.entries({ "Run ID": analysis.run_id, "Analysis IDs": analysis.analysis_run_ids.join(", "), "Scoring version": analysis.scoring_version, "Analysis plan SHA-256": analysis.analysis_plan_sha256, "Code commit": analysis.code_commit, "Создано": analysis.created_at }).map(([label, value]) => <div key={label}><dt>{label}</dt><dd><code>{value ?? "—"}</code></dd></div>)}
    </dl>
    <div className="research-controls">
      <label>Вариант анализа<select value={variant} onChange={(event) => setVariant(event.target.value)}>{variants.map((value) => <option key={value}>{value}</option>)}</select></label>
      <label>Поле анализа<select value={field} onChange={(event) => setField(event.target.value)}>{fields.map((value) => <option key={value} value={value}>{fieldLabel(value)}</option>)}</select></label>
      <label>Семейство контрастов<select value={family} onChange={(event) => setFamily(event.target.value)}>
        <option value="primary">Основные</option><option value="secondary">Вторичные</option><option value="exploratory">Поисковые</option><option value="">Все семейства</option>
      </select></label>
    </div>
    {!rows.length && <Empty title="Сохранённый анализ не содержит строк" />}
    {docTypes.map((docType) => {
      const accuracy = analysis.condition_accuracy.filter((row) => row.analysis_variant === variant && row.doc_type === docType && row.field_name === field);
      const contrasts = analysis.contrasts.filter((row) => row.analysis_variant === variant && row.doc_type === docType && row.field_name === field && (!family || row.family === family));
      return <section key={docType} className="research-analysis-stratum" aria-label={docType}>
        <h4>{docType === "contract" ? "Договоры" : docType === "boq" ? "Сметы" : docType} · {variant} · {fieldLabel(field)}</h4>
        <div className="table-scroll" role="region" aria-label={`Точность: ${docType}`} tabIndex={0}><table>
          <caption>Точность по условиям · доля [0, 1] · 95% ДИ без поправки</caption>
          <thead><tr>{["Условие", "n документов", "Точность", "Нижняя граница ДИ", "Верхняя граница ДИ"].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{accuracy.map((row, i) => <tr key={i}>{[row.condition, row.n_docs, row.accuracy, row.ci_low, row.ci_high].map((value, i) => <td key={i}>{cell(value)}</td>)}</tr>)}</tbody>
        </table></div>
        {!accuracy.length && <p>Для выбранного поля нет строк точности.</p>}
        <div className="table-scroll" role="region" aria-label={`Контрасты: ${docType}`} tabIndex={0}><table>
          <caption>Контрасты · эффект и 95% ДИ в п.п. · Holm для основных тестов</caption>
          <thead><tr>{["Контраст", "Семейство", "n документов", "Эффект, п.п.", "Нижняя граница, п.п.", "Верхняя граница, п.п.", "p bootstrap", "p Holm", "Решение сервера"].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{contrasts.map((row, i) => <tr key={i}>{[row.contrast_id, row.family, row.n_docs, row.estimate_pp, row.ci_low_pp, row.ci_high_pp, row.p_boot, row.p_holm, analysis.is_pilot && row.decision ? decisions.pilot_not_confirmatory : (decisions[row.decision] ?? row.decision)].map((value, i) => <td key={i}>{cell(value)}</td>)}</tr>)}</tbody>
        </table></div>
        {!contrasts.length && <p>Для выбранного поля и семейства нет контрастов.</p>}
      </section>;
    })}
    <details className="prediction-inspector"><summary>Полный снимок анализа (JSON)</summary><pre className="research-json">{JSON.stringify(analysis, null, 2)}</pre></details>
  </>;
}

export function ResearchAnalysisPanel({ runId }: { runId: string }) {
  const query = useQuery({ queryKey: ["research-analysis", runId], queryFn: () => researchApi.analysis(runId), retry: false });
  return <section className="research-analysis" aria-label="Результаты анализа">
    <div className="panel-toolbar"><h3>Результаты анализа</h3><Button variant="ghost" disabled={query.isFetching} onClick={() => query.refetch()}>Обновить анализ</Button></div>
    {query.isPending ? <Loading /> : query.isError ? analysisMissing(query.error) ? <Empty title="Анализ ещё не выполнен">
      <p>{USE_MOCKS ? "Демо не содержит измеренной точности или gold-разметки." : "Сохранённого анализа этого прогона нет. После завершения выполните score и analyze через CLI; для pilot укажите --pilot."}</p>
      <p>Завершённые вызовы и outcome=ok не являются показателями точности.</p>
    </Empty> : <ErrorState error={query.error} retry={query.refetch} /> : query.data.run_id !== runId ? <p role="alert" className="error">API вернул анализ другого прогона. Обновите данные.</p> : <ResearchAnalysisResults key={`${runId}:${query.data.analysis_run_ids.join(":")}`} analysis={query.data} />}
  </section>;
}
