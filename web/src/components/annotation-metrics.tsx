"use client";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { annotationApi, uncertainAnnotationWrite } from "@/lib/api/annotation";
import { ApiError } from "@/lib/api/client";
import type { FieldMetrics, GroupMetrics, ScoreResult, ScoreRun, TaskDetail } from "@/lib/api/annotation-types";
import { formatInterval, formatKappa, formatPercent, groupOrder, isSmallN, languageOrder } from "@/lib/annotation";
import { annotationCopy, fieldLabel, languageLabel, type AnnotationCopy } from "@/lib/annotation-copy";
import { formatNumber } from "@/lib/number-format";
import { mergeAcknowledgedScore } from "@/lib/annotation-cache";
import { AnnotationProblem } from "./annotation-problem";
import { DisplayDate } from "./display-date";
import { Empty, ErrorState, Loading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { useAccessRefusal } from "./use-access-refusal";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function AnnotationMetrics({ task, readBlocked = false }: { task: TaskDetail; readBlocked?: boolean }) {
  // Local filters, errors and pending mutations belong to one task only.
  return <TaskMetrics key={task.id} task={task} readBlocked={readBlocked} />;
}

function TaskMetrics({ task, readBlocked }: { task: TaskDetail; readBlocked: boolean }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const agreement = useQuery({ queryKey: ["annotation-agreement", task.id], queryFn: () => annotationApi.agreement(task.id) });
  const scores = useQuery({ queryKey: ["annotation-scores", task.id], queryFn: () => annotationApi.scores(task.id) });
  const scoreRefusal = useAccessRefusal(["annotation-scores", task.id], scores.error);
  const [filter, setFilter] = useState("");
  const sending = useRef(false);
  const [outcomeUnknown, setOutcomeUnknown] = useState(false);
  const compute = useMutation({
    mutationFn: (methodFilter: string | null) => annotationApi.score(task.id, methodFilter),
    onSuccess: async (run) => {
      setOutcomeUnknown(false);
      // An earlier POST can finish after a read was refused. Updating the cache
      // here would count as a successful read and clear that refusal. Only the
      // following GET may restore visibility in this case.
      // Query state can already contain a refusal before React has rendered it.
      const readError = client.getQueryState(["annotation-scores", task.id])?.error;
      const refusedNow = readError instanceof ApiError && [401, 403, 404].includes(readError.status);
      if (!scoreRefusal && !refusedNow) {
        client.setQueryData<ScoreRun[]>(["annotation-scores", task.id], (current) => mergeAcknowledgedScore(current, run));
      }
      await client.invalidateQueries({ queryKey: ["annotation-scores", task.id] });
    },
    onError: async (error) => {
      if (!uncertainAnnotationWrite(error)) return;
      // The append-only score may have committed before its response was lost.
      // Read the stored list; never automatically repeat the calculation.
      setOutcomeUnknown(true);
      await client.invalidateQueries({ queryKey: ["annotation-scores", task.id] });
    },
    onSettled: () => { sending.current = false; },
    retry: false,
  });
  function calculate() {
    // The pending render cannot fence activations in the same event batch.
    if (sending.current || readBlocked || scoreRefusal) return;
    sending.current = true;
    compute.mutate(filter || null);
  }
  const latest = scores.data?.[0];
  return (
    <>
      <section className="panel" aria-labelledby="ann-agreement-title">
        <div className="panel-toolbar"><h2 id="ann-agreement-title">{copy.agreementTitle}</h2></div>
        {task.annotators_required === 1 || agreement.data?.applicable === false ? (
          <p className="notice" role="status" data-banner="single_annotator">{copy.bannerSingleAnnotator}</p>
        ) : agreement.isPending ? <Loading /> : agreement.isError ? <ErrorState error={agreement.error} retry={agreement.refetch} /> : (
          <>
            <p>{copy.docsWithBoth}: <strong className="tabular-nums">{formatNumber(agreement.data.docs_with_both ?? 0)}</strong></p>
            {!(agreement.data.fields ?? []).length ? <Empty title={copy.agreementNone} /> : (
              <div className="table-scroll">
                <table>
                  <thead><tr>
                    <th scope="col">{copy.colField}</th><th scope="col">{copy.colN}</th><th scope="col">{copy.colAgreed}</th>
                    <th scope="col">{copy.colPercent}</th><th scope="col">{copy.colKappa}</th>
                  </tr></thead>
                  <tbody>{(agreement.data.fields ?? []).map((f) => (
                    <tr key={f.field_name}>
                      <th scope="row">{fieldLabel(copy, f.field_name)}</th>
                      <td className="tabular-nums">{formatNumber(f.n)}</td>
                      <td className="tabular-nums">{formatNumber(f.agreed)}</td>
                      <td className="tabular-nums">{formatPercent(f.percent)}</td>
                      <td className="tabular-nums">{formatKappa(f.kappa)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>
      <section className="panel" aria-labelledby="ann-scores-title">
        <div className="panel-toolbar">
          <h2 id="ann-scores-title">{copy.scoresTitle}</h2>
          <div className="ann-actions">
            <label className="inline-label">{copy.methodFilter}
              <select name="method-filter" value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="">{copy.methodAll}</option>
                <option value="rule">{copy.groupRule}</option>
                <option value="rule+llm">{copy.groupRuleLlm}</option>
              </select>
            </label>
            <Button type="button" disabled={compute.isPending || readBlocked || !!scoreRefusal} onClick={calculate}>{compute.isPending ? copy.computing : copy.computeMetrics}</Button>
          </div>
        </div>
        <AnnotationProblem error={compute.error} />
        {outcomeUnknown && <p className="notice" role="status" data-score-uncertain>{copy.scoreOutcomeUnknown} <Button type="button" variant="outline" disabled={scores.isFetching} onClick={() => { void scores.refetch(); }}>{copy.refresh}</Button></p>}
        {scoreRefusal ? <ErrorState error={scoreRefusal} retry={scores.refetch} /> : scores.isPending ? <Loading /> : scores.isError && !latest ? <ErrorState error={scores.error} retry={scores.refetch} /> : <>
          {scores.isError && <p className="notice" role="status">{copy.scoresRefreshFailed} <Button type="button" variant="outline" disabled={scores.isFetching} onClick={() => { void scores.refetch(); }}>{copy.refresh}</Button></p>}
          {latest ? <ScoreView run={latest} /> : <Empty title={copy.noScores} />}
        </>}
      </section>
    </>
  );
}

export function ScoreView({ run }: { run: ScoreRun }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const result: ScoreResult = run.result;
  return (
    <div className="ann-score" data-score-run={run.id}>
      <p className="muted">{copy.scoreRun} <DisplayDate value={run.created_at} /> · <code>{run.normalization_version}</code> · <code>{run.matching_version}</code></p>
      <p data-score-method>{copy.scoreMethods}: <strong>{run.method_filter ? groupTitle(run.method_filter, copy) : copy.methodAll}</strong></p>
      {result.single_annotator && <p className="notice" role="status" data-banner="single_annotator">{copy.bannerSingleAnnotator}</p>}
      {!result.gold_complete && <p className="notice" role="status" data-banner="gold_incomplete">{copy.bannerGoldIncomplete}</p>}
      {result.assisted_biased && <p className="notice" role="status" data-banner="assisted_biased">{copy.bannerAssistedBiased}</p>}
      {result.warnings.includes("nothing_scored") && <p className="notice" role="status" data-banner="nothing_scored">{copy.bannerNothingScored}</p>}
      <p className="tabular-nums">
        {copy.docsTotal}: {formatNumber(result.docs_total)} · {copy.docsScored}: {formatNumber(result.docs_scored)} · {copy.bannerNoExtraction}: {formatNumber(result.docs_without_extraction)} · <span data-score-filtered>{copy.docsFilteredOut}: {formatNumber(result.docs_filtered_out)}</span>
      </p>
      {groupOrder(Object.keys(result.groups)).map((key) => <GroupTable key={key} name={key} group={result.groups[key]} copy={copy} />)}
      <LanguageBreakdown result={result} copy={copy} />
      <p className="muted">{copy.ciNote}</p>
    </div>
  );
}

function groupTitle(name: string, copy: AnnotationCopy): string {
  return name === "rule" ? copy.groupRule : name === "rule+llm" ? copy.groupRuleLlm : copy.groupUnknown;
}
function ci(metrics: FieldMetrics, key: string): string {
  return formatInterval(metrics.ci95[key]);
}

type LanguageBasis = "document" | "evidence";

/** "По языку / Тіл бойынша": the same per-field table, grouped by document language or by the
 * language of the evidence page. Older runs without these keys show an empty notice. */
export function LanguageBreakdown({ result, copy }: { result: ScoreResult; copy: AnnotationCopy }) {
  const [basis, setBasis] = useState<LanguageBasis>("document");
  const source = basis === "document" ? result.by_document_language : result.by_evidence_language;
  const methods = groupOrder(Object.keys(source ?? {}));
  const info = result.evidence_language;
  return (
    <section className="ann-language" aria-labelledby="ann-language-title" data-basis={basis}>
      <h3 id="ann-language-title">{copy.langTitle}</h3>
      <label className="inline-label">{copy.langBasis}
        <select name="language-basis" value={basis} onChange={(e) => setBasis(e.target.value as LanguageBasis)}>
          <option value="document">{copy.langBasisDocument}</option>
          <option value="evidence">{copy.langBasisEvidence}</option>
        </select>
      </label>
      {basis === "evidence" && result.warnings.includes("evidence_page_text_unavailable") && (
        <p className="notice" role="status" data-banner="evidence_page_text_unavailable">{copy.langTextUnavailable}</p>
      )}
      {basis === "evidence" && info && (
        <p className="muted tabular-nums">
          {copy.langUnits}: {languageOrder(Object.keys(info.units)).map((lang) => `${languageLabel(copy, lang)} ${formatNumber(info.units[lang])}`).join(" · ")}
        </p>
      )}
      {!methods.length ? <Empty title={copy.langNone} /> : (
        <>
          {methods.map((method) => {
            const buckets = source?.[method] ?? {};
            return languageOrder(Object.keys(buckets)).map((lang) => (
              <GroupTable
                key={`${method}:${lang}`}
                name={`${method}:${lang}`}
                title={`${groupTitle(method, copy)} · ${languageLabel(copy, lang)}`}
                group={buckets[lang]}
                copy={copy}
                warnSmallN
              />
            ));
          })}
          <p className="muted">{copy.langSmallNote}</p>
        </>
      )}
    </section>
  );
}

export function GroupTable({ name, group, copy, title, warnSmallN = false }: { name: string; group: GroupMetrics; copy: AnnotationCopy; title?: string; warnSmallN?: boolean }) {
  const heading = title ?? groupTitle(name, copy);
  return (
    <div className="ann-group" data-group={name}>
      <h3>{heading} <span className="muted tabular-nums">· {formatNumber(group.docs)} {copy.groupDocs}</span></h3>
      <div className="table-scroll">
        <table>
          <caption className="sr-only">{heading}</caption>
          <thead><tr>
            <th scope="col">{copy.colField}</th><th scope="col">{copy.colN}</th>
            <th scope="col">{copy.colPrecision}</th><th scope="col">{copy.colRecall}</th><th scope="col">{copy.colF1}</th>
            <th scope="col">{copy.colAccuracy}</th>
            <th scope="col">{copy.colPrecision} · {copy.colCi}</th><th scope="col">{copy.colRecall} · {copy.colCi}</th>
            <th scope="col">{copy.colAccuracy} · {copy.colCi}</th>
            <th scope="col">{copy.colTp}</th><th scope="col">{copy.colFp}</th><th scope="col">{copy.colFn}</th><th scope="col">{copy.colTn}</th>
            <th scope="col">{copy.colDisputedPending}</th><th scope="col">{copy.colExcluded}</th>
          </tr></thead>
          <tbody>
            {Object.entries(group.fields).map(([field, m]) => (
              <tr key={field}>
                <th scope="row">{fieldLabel(copy, field)}</th>
                <td className="tabular-nums">
                  {formatNumber(m.n)}
                  {warnSmallN && isSmallN(m.n) && <> <span data-small-n><Badge tone="warning">{copy.langSmallN}</Badge></span></>}
                </td>
                <td className="tabular-nums">{formatPercent(m.precision)}</td>
                <td className="tabular-nums">{formatPercent(m.recall)}</td>
                <td className="tabular-nums">{formatPercent(m.f1)}</td>
                <td className="tabular-nums">{formatPercent(m.accuracy)}</td>
                <td className="tabular-nums">{ci(m, "precision")}</td>
                <td className="tabular-nums">{ci(m, "recall")}</td>
                <td className="tabular-nums">{ci(m, "accuracy")}</td>
                <td className="tabular-nums">{formatNumber(m.tp)}</td>
                <td className="tabular-nums">{formatNumber(m.fp)}</td>
                <td className="tabular-nums">{formatNumber(m.fn)}</td>
                <td className="tabular-nums">{formatNumber(m.tn)}</td>
                <td className="tabular-nums">{formatNumber(m.disputed)} / {formatNumber(m.pending)}</td>
                <td className="tabular-nums">{formatNumber(m.excluded_ambiguous)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {group.lines && (
        <dl className="config-grid" aria-label={copy.lineMetrics}>
          <div><dt>{copy.goldLines}</dt><dd className="tabular-nums">{formatNumber(group.lines.gold_lines)}</dd></div>
          <div><dt>{copy.matched}</dt><dd className="tabular-nums">{formatNumber(group.lines.matched)}</dd></div>
          <div><dt>{copy.lineRecall}</dt><dd className="tabular-nums">{formatPercent(group.lines.line_recall)} ({formatInterval(group.lines.line_recall_ci95)})</dd></div>
          <div><dt>{copy.unmatchedGold}</dt><dd className="tabular-nums">{formatNumber(group.lines.unmatched_gold)}</dd></div>
          <div><dt>{copy.spurious}</dt><dd className="tabular-nums">{formatNumber(group.lines.spurious_predicted)}</dd></div>
        </dl>
      )}
    </div>
  );
}
