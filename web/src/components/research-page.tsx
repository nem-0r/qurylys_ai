"use client";
import { formatNumber } from "@/lib/number-format";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { callLabel, conditionLabel, enumLabel } from "@/lib/enum-label";
import { useEffect, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { LockKeyhole } from "lucide-react";
import { ApiError, USE_MOCKS } from "@/lib/api/client";
import { apiErrorCopy } from "@/lib/api-error-copy";
import { ApiProblem } from "./api-problem";
import { researchApi } from "@/lib/api/research";
import {
  CONDITIONS,
  type Experiment,
  type ExperimentCreate,
  type FreezeInput,
  type ResearchCall,
  type ResearchRun,
  type RunAction,
  type RunKind,
} from "@/lib/api/research-types";
import {
  completionMatrix,
  EXPERIMENT_BADGES,
  isLive,
  RUN_BADGES,
} from "@/lib/research";
import { ResearchAnalysisPanel } from "./research-analysis";
import { Badge, CallBadge } from "./ui/badge";
import { ResearchStatusSummary } from "./research-status-summary";
import { Button } from "./ui/button";
import { Dialog, DialogContent } from "./ui/dialog";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
function Json({ value }: { value: unknown }) {
  return <pre className="research-json">{JSON.stringify(value, null, 2)}</pre>;
}
function Problem({ error }: { error: unknown }) {
  return error ? <ApiProblem error={error instanceof Error ? error : new Error("Research request failed")} /> : null;
}
function Facts({ values, dates = {} }: { values: Record<string, unknown>; dates?: Record<string, string | null> }) {
  const { t } = useI18n();
  return (
    <dl className="config-grid">
      {Object.entries(values).map(([label, value]) => (
        <div key={label}>
          <dt>{t.researchFacts[label as keyof typeof t.researchFacts] ?? label}</dt>
          <dd>
            <code>{value == null ? "—" : typeof value === "number" ? formatNumber(value) : String(value)}</code>
          </dd>
        </div>
      ))}
      {Object.entries(dates).map(([label, value]) => <div key={label}><dt>{t.researchFacts[label as keyof typeof t.researchFacts] ?? label}</dt><dd>{value ? <DisplayDate value={value} /> : "—"}</dd></div>)}
    </dl>
  );
}
export function ResearchPage() {
  const { t } = useI18n();
  const query = useQuery({
    queryKey: ["experiments"],
    queryFn: researchApi.experiments,
  });
  const [selection, setSelection] = useState("");
  const [create, setCreate] = useState(false);
  const selected =
    query.data?.find((e) => e.id === selection) ?? query.data?.[0];
  return (
    <>
      <PageHeading
        title={t.research.title}
        description={t.ui.researchSubtitle}
        action={
          <Button onClick={() => setCreate(true)}>{t.ui.createExperiment}</Button>
        }
      />
      {USE_MOCKS && (
        <p className="dataset-note">{t.ui.researchMock}</p>
      )}
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} retry={query.refetch} />
      ) : (
        <>
          <section className="panel experiment-list">
            <div className="panel-toolbar">
              <h2>{t.ui.experiments}</h2>
              <Button variant="ghost" onClick={() => query.refetch()}>{t.ui.refresh}</Button>
            </div>
            {!query.data.length && <Empty title={t.ui.noExperiments} />}
            {query.data.map((item) => (
              <button
                key={item.id}
                className={`experiment-option ${selected?.id === item.id ? "selected" : ""}`}
                onClick={() => setSelection(item.id)}
              >
                <strong>{item.name}</strong>
                <span>
                  {item.provider} · {item.model_id}
                </span>
                <Badge tone={EXPERIMENT_BADGES[item.status]?.tone}>
                  {enumLabel(t.experimentStates, item.status, t.ui.unknownStatus)}
                </Badge>
              </button>
            ))}
          </section>
          {selected && <ExperimentDetail key={selected.id} id={selected.id} />}
        </>
      )}
      <ExperimentForm
        open={create}
        close={() => setCreate(false)}
        created={(id) => {
          setSelection(id);
          setCreate(false);
        }}
      />
    </>
  );
}
function ExperimentForm({
  open,
  close,
  created,
}: {
  open: boolean;
  close: () => void;
  created: (id: string) => void;
}) {
  const { t } = useI18n();
  const client = useQueryClient();
  const [input, setInput] = useState(
    '{\n  "name": "",\n  "provider": "",\n  "model_id": "",\n  "prompt_version": "v1",\n  "repetitions": 3,\n  "params": {"temperature": 0, "top_p": 1, "max_output_tokens": 2048},\n  "prompt_template_text": {\n    "contract": {"system": "", "user": "{document_text}"},\n    "boq": {"system": "", "user": "{document_text}"}\n  },\n  "output_schema": {}\n}',
  );
  const mutation = useMutation({
    mutationFn: async () =>
      researchApi.createExperiment(JSON.parse(input) as ExperimentCreate),
    onSuccess: async (row) => {
      await client.invalidateQueries({ queryKey: ["experiments"] });
      created(row.id);
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <DialogContent
        title={t.ui.newExperiment}
        description={t.ui.experimentHelp}
      >
        <form
          className="form-stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <label>{t.ui.configJson}<textarea
              id="experiment-config" name="experiment-config"
              rows={18}
              required
              value={input}
              onChange={(e) => setInput(e.target.value)}
              spellCheck={false}
            />
          </label>
          <Problem error={mutation.error} />
          <Button disabled={mutation.isPending}>{t.ui.createDraft}</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
function ExperimentDetail({ id }: { id: string }) {
  const { t } = useI18n();
  const query = useQuery({
    queryKey: ["experiment", id],
    queryFn: () => researchApi.experiment(id),
  });
  const [freeze, setFreeze] = useState(false);
  if (query.isPending) return <Loading />;
  if (query.isError)
    return <ErrorState error={query.error} retry={query.refetch} />;
  const e = query.data;
  return (
    <>
      <section className="panel">
        <div className="panel-toolbar">
          <h2>{e.name}</h2>
          <Badge tone={EXPERIMENT_BADGES[e.status]?.tone}>
            {e.frozen_at && <LockKeyhole size={12} />}
            {enumLabel(t.experimentStates, e.status, t.ui.unknownStatus)}
          </Badge>
        </div>
        <Facts
          dates={{ "Frozen at": e.frozen_at }}
          values={{
            ID: e.id,
            Path: e.path,
            Model: `${e.provider} / ${e.model_id}`,
            "Prompt version": e.prompt_version,
            Repetitions: e.repetitions,
            "Order seed": e.call_order_seed,
            "Model seed": e.model_seed,
            "Bootstrap seed": e.bootstrap_seed,
            "Freeze SHA-256": e.freeze_sha256,
            "Derived from": e.derived_from_id,
            "Budget cap USD": e.budget_cap_usd,
          }}
        />
        {e.frozen_at ? (
          <p className="dataset-note">
            <LockKeyhole size={14} />{" "}{t.ui.frozenHelp}</p>
        ) : (
          <p className="dataset-note">{t.ui.draftHelp}</p>
        )}
        <details className="prediction-inspector" open={!!e.freeze_manifest}>
          <summary>{t.ui.manifest}</summary>
          {e.freeze_manifest ? (
            <Json value={e.freeze_manifest} />
          ) : (
            <p>{t.ui.noManifest}</p>
          )}
        </details>
        {e.status === "draft" && (
          <Button variant="outline" onClick={() => setFreeze(true)}>{t.ui.freeze}</Button>
        )}
      </section>
      <FreezeForm experiment={e} open={freeze} close={() => setFreeze(false)} />
      <RunsPanel experiment={e} />
    </>
  );
}
function FreezeForm({
  experiment,
  open,
  close,
}: {
  experiment: Experiment;
  open: boolean;
  close: () => void;
}) {
  const { t } = useI18n();
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (input: FreezeInput) =>
      researchApi.freeze(experiment.id, input),
    onSuccess: async () => {
      await client.invalidateQueries({
        queryKey: ["experiment", experiment.id],
      });
      await client.invalidateQueries({ queryKey: ["experiments"] });
      close();
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <DialogContent
        title={t.ui.freezeQuestion}
        description={t.ui.freezeHelp}
      >
        <form
          className="form-stack"
          onSubmit={(e) => {
            e.preventDefault();
            const d = new FormData(e.currentTarget);
            mutation.mutate({
              normalization_sha256: String(d.get("normalization")),
              scoring_sha256: String(d.get("scoring")),
              dataset_id: String(d.get("dataset")) || null,
              frozen_by: String(d.get("author")) || "researcher",
            });
          }}
        >
          <label>
            {t.ui.normalizationHash}
            <input name="normalization" required pattern="[a-fA-F0-9]{64}" />
          </label>
          <label>
            {t.ui.scoringHash}
            <input name="scoring" required pattern="[a-fA-F0-9]{64}" />
          </label>
          <label>{t.ui.freezeDataset}<input name="dataset" />
          </label>
          <label>{t.ui.freezeAuthor}<input name="author" defaultValue="researcher" />
          </label>
          <Problem error={mutation.error} />
          <Button disabled={mutation.isPending}>{t.ui.confirmFreeze}</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
export function RunsPanel({ experiment }: { experiment: Experiment }) {
  const { t, locale } = useI18n();
  const runs = useQuery({
    queryKey: ["research-runs", experiment.id],
    queryFn: () => researchApi.runs(experiment.id),
    refetchInterval: (query) => query.state.data?.some((run) => isLive(run.status)) ? 2500 : false,
  });
  const serverRuns = runs.data ?? [];
  const [opened, setOpened] = useState("");
  const [dataset, setDataset] = useState("");
  const [confirmation, setConfirmation] = useState<RunKind | null>(null);
  const client = useQueryClient();
  const pilotDone = !runs.isError && serverRuns.some((run) => run.kind === "pilot" && run.status === "completed");
  const finalExists = serverRuns.some((run) => run.kind === "final" && run.status !== "cancelled");
  const mutation = useMutation({
    mutationFn: (kind: RunKind) =>
      researchApi.createRun(experiment.id, {
        kind,
        ...(dataset.trim() ? { dataset_id: dataset.trim() } : {}),
      }),
    retry: false,
    onSuccess: async (row) => {
      await client.cancelQueries({ queryKey: ["research-runs", experiment.id] });
      client.setQueryData<ResearchRun[]>(["research-runs", experiment.id], (old = []) => [...old.filter((run) => run.id !== row.id), row]);
      setOpened(row.id);
      setConfirmation(null);
      await runs.refetch();
    },
  });
  const [finalRefusal, setFinalRefusal] = useState("");
  const finalReason =
    finalRefusal ||
    (runs.isPending || runs.isError
      ? t.ui.loadRunsFirst
      : experiment.status !== "frozen"
      ? t.ui.needsFrozen
      : !experiment.freeze_manifest?.dataset
        ? t.ui.needsDataset
        : finalExists
          ? t.ui.finalExists
          : !pilotDone
            ? t.ui.needsPilot
            : "");
  const runId = opened || serverRuns.at(-1)?.id || "";
  return (
    <section className="panel">
      <div className="panel-toolbar">
        <h2>{t.ui.runs}</h2>
        <Button variant="ghost" disabled={runs.isFetching} onClick={() => runs.refetch()}>{t.ui.refreshRuns}</Button>
      </div>
      <p className="dataset-note">{t.ui.runsHelp}</p>
      <div className="research-controls">
        <label>{t.ui.datasetIfNeeded}<input
            id="research-dataset" name="research-dataset"
            value={dataset}
            onChange={(e) => {
              setDataset(e.target.value);
              setFinalRefusal("");
            }}
            placeholder={t.ui.autoSelect}
          />
        </label>
        <Button
          onClick={() => {
            mutation.reset();
            setConfirmation("pilot");
          }}
        >{t.ui.createPilot}</Button>
        <span
          tabIndex={0}
          title={finalReason || t.ui.finalRequirements}
        >
          <Button
            disabled={!!finalReason}
            onClick={() => {
              mutation.reset();
              setConfirmation("final");
            }}
          >{t.ui.createFinal}</Button>
        </span>
      </div>
      {finalReason && <p className="small muted">{finalReason}</p>}
      {experiment.status === "frozen" && !finalExists && (
        <Button
          variant="ghost"
          onClick={() => {
            mutation.reset();
            setConfirmation("final");
          }}
        >{t.ui.checkFinal}</Button>
      )}
      {runs.isPending && <Loading />}
      {runs.isError && <ErrorState error={runs.error} retry={runs.refetch} />}
      {!runs.isPending && !runs.isError && !serverRuns.length && <p>{t.ui.noRuns}</p>}
      {serverRuns.map((run) => {
        const state = run.status;
        return (
          <button
            className={`experiment-option ${runId === run.id ? "selected" : ""}`}
            key={run.id}
            onClick={() => setOpened(run.id)}
          >
            <code>{run.id}</code>
            <Badge tone="info">{enumLabel(t.enums.runKind, run.kind, t.ui.unknownType)}</Badge>
            <Badge tone={RUN_BADGES[state]?.tone} live={state === "in_progress"}>
              {enumLabel(t.runStates, state, t.ui.unknownStatus)}
            </Badge>
            {runs.isError && <span className="error">{t.ui.staleList}</span>}
          </button>
        );
      })}
      <form
        className="research-controls"
        onSubmit={(e) => {
          e.preventDefault();
          setOpened(String(new FormData(e.currentTarget).get("runId")).trim());
        }}
      >
        <label>{t.ui.openRun}<input name="runId" required />
        </label>
        <Button variant="outline">{t.ui.open}</Button>
      </form>
      {runId ? (
        <RunDetail
          key={runId}
          id={runId}
          repetitions={experiment.repetitions}
          configId={experiment.id}
          onChange={async () => {
            await Promise.all([
              client.invalidateQueries({ queryKey: ["research-progress"] }),
              client.invalidateQueries({ queryKey: ["research-runs", experiment.id] }),
            ]);
          }}
        />
      ) : (
        <Empty title={t.ui.chooseRun} />
      )}
      <Dialog
        open={!!confirmation}
        onOpenChange={(v) => {
          if (!v) setConfirmation(null);
        }}
      >
        <DialogContent
          title={t.ui.createRunQuestion.replace("{kind}", enumLabel(t.enums.runKind, confirmation, t.ui.unknownType))}
          description={t.ui.createRunHelp}
        >
          <p>{t.ui.dataset}: {dataset || t.ui.autoSelectLower}</p>
          <Problem error={mutation.error} />
          <div className="research-controls">
            <Button variant="outline" onClick={() => setConfirmation(null)}>{t.ui.back}</Button>
            <Button
              disabled={mutation.isPending}
              onClick={() =>
                confirmation &&
                mutation.mutate(confirmation, {
                  onError: (error) => {
                    if (confirmation === "final")
                      setFinalRefusal(apiErrorCopy(error instanceof ApiError ? error.problem : undefined, locale));
                  },
                })
              }
            >{t.ui.confirmCreate}</Button>
          </div>
        </DialogContent>
      </Dialog>
    </section>
  );
}
export function RunDetail({
  id,
  repetitions,
  configId,
  onChange,
}: {
  id: string;
  repetitions: number;
  configId: string;
  onChange: () => Promise<unknown>;
}) {
  const { t, locale } = useI18n();
  const query = useQuery({
    queryKey: ["research-progress", id],
    queryFn: () => researchApi.progress(id),
    refetchInterval: (q) => (isLive(q.state.data?.status) ? 2500 : false),
  });
  const queryClient = useQueryClient();
  const currentStatus = query.data?.status;
  useEffect(() => {
    if (currentStatus && !isLive(currentStatus)) {
      void queryClient.invalidateQueries({ queryKey: ["research-calls", id] });
      void queryClient.invalidateQueries({ queryKey: ["research-matrix", id] });
      void queryClient.invalidateQueries({ queryKey: ["research-analysis", id] });
    }
  }, [currentStatus, id, queryClient]);
  const [confirmation, setConfirmation] = useState<RunAction | null>(null);
  const mutation = useMutation({
    mutationFn: (action: RunAction) => researchApi.control(id, action),
    retry: false,
    onSuccess: async () => {
      setConfirmation(null);
      await onChange();
    },
    onError: onChange,
  });
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} retry={query.refetch} />;
  if (!query.data.config_id) return <p role="alert" className="error">{t.ui.missingConfig}</p>;
  if (query.data.config_id !== configId) return <p role="alert" className="error">{t.ui.wrongConfig}{" "}<code>{query.data.config_id}</code>{t.ui.wrongConfigHelp}</p>;
  const p = query.data,
    badge = RUN_BADGES[p.status];
  const actions: RunAction[] =
    p.status === "planned"
      ? ["start", "cancel"]
      : p.status === "in_progress"
        ? ["pause", "cancel"]
        : ["paused", "incomplete"].includes(p.status)
          ? ["resume", "cancel"]
          : [];
  const labels = {
    start: t.ui.startRun.replace("{kind}", enumLabel(t.enums.runKind, p.kind, t.ui.unknownType)),
    pause: t.ui.pause,
    resume: t.ui.resume,
    cancel: t.ui.cancelRun,
  };
  return (
    <div className="research-run-detail">
      <div className="panel-toolbar">
        <h3>
          <code>{id}</code>
        </h3>
        <Badge tone="info">{enumLabel(t.enums.runKind, p.kind, t.ui.unknownType)}</Badge>
        <Badge tone={badge?.tone} live={p.status === "in_progress"}>{enumLabel(t.runStates, p.status, t.ui.unknownStatus)}</Badge>
      </div>
      <Facts values={{ "Config ID": p.config_id, "Dataset ID": p.dataset_id }} />
      <div className="research-controls">
        {actions.map((action) => (
          <Button
            key={action}
            variant={action === "cancel" ? "outline" : "default"}
            onClick={() => {
              mutation.reset();
              setConfirmation(action);
            }}
          >
            {labels[action]}
          </Button>
        ))}
        <Button variant="ghost" onClick={() => query.refetch()}>{t.ui.refresh}</Button>
      </div>
      {p.failure_reason && <>
        <p className="error">{p.failure_reason === "budget cap reached" ? (locale === "kk" ? "Шығындар шегіне жетті." : "Достигнут лимит расходов.") : (locale === "kk" ? "Прогон тоқтатылды. Қайта бастамас бұрын күйі мен баптауларын тексеріңіз." : "Прогон остановлен. Перед повтором проверьте его состояние и настройки.")}</p>
        <details><summary>{locale === "kk" ? "Сервер диагностикасы (бастапқы мәтін)" : "Диагностика сервера (исходный текст)"}</summary><pre>{p.failure_reason}</pre></details>
      </>}
      <ResearchStatusSummary progress={p} />
      <p>
        {t.ui.callTerminal}: {formatNumber(p.by_status.terminal)} / {formatNumber(p.planned_calls)} · {t.researchFacts["Cost USD"]}
        (ledger): <code>{p.cost_usd}</code>
      </p>
      <progress
        className="research-progress"
        aria-label={t.ui.completedCalls}
        max={p.planned_calls || 1}
        value={p.by_status.terminal}
      />
      <p className="small muted">{t.ui.terminalHelp}</p>
      <ResearchAnalysisPanel key={id} runId={id} />
      <CallsInspector
        id={id}
        repetitions={repetitions}
        live={isLive(p.status)}
      />
      <Dialog
        open={!!confirmation}
        onOpenChange={(v) => {
          if (!v) setConfirmation(null);
        }}
      >
        <DialogContent
          title={confirmation ? `${labels[confirmation]}?` : t.ui.confirmation}
          description={
            confirmation === "cancel"
              ? t.ui.cancelRunHelp
              : confirmation === "start"
                ? t.ui.startRunHelp
                : confirmation === "resume"
                  ? t.ui.resumeHelp
                  : t.ui.pauseHelp
          }
        >
          <code>{id}</code>
          <Problem error={mutation.error} />
          <div className="research-controls">
            <Button variant="outline" onClick={() => setConfirmation(null)}>{t.ui.back}</Button>
            <Button
              disabled={mutation.isPending}
              onClick={() => confirmation && mutation.mutate(confirmation)}
            >{t.ui.confirm}</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
export function CallsInspector({
  id,
  repetitions,
  live,
}: {
  id: string;
  repetitions: number | null;
  live: boolean;
}) {
  const { t } = useI18n();
  const [condition, setCondition] = useState("");
  const [outcome, setOutcome] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const query = useInfiniteQuery({
    queryKey: ["research-calls", id],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      researchApi.calls(id, {
        cursor: pageParam,
        include_raw: false,
        limit: 50,
      }),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    refetchInterval: live ? 3000 : false,
  });
  const matrixQuery = useQuery({
    queryKey: ["research-matrix", id],
    queryFn: () => researchApi.allCalls(id),
    refetchInterval: live ? 3000 : false,
  });
  const matrixCalls = matrixQuery.data ?? [];
  const calls = [
    ...new Map(
      (query.data?.pages.flatMap((p) => p.items) ?? []).map((c) => [c.id, c]),
    ).values(),
  ];
  const filtered = calls.filter(
    (c) =>
      (!condition || c.condition === condition) &&
      (!outcome ||
        c.outcome === outcome ||
        (outcome === "model_failure" &&
          ["invalid_json", "schema_error"].includes(c.outcome ?? "")) ||
        c.status === outcome),
  );
  const selected = calls.find((c) => c.id === selectedId);
  // The API exposes raw content on a calls page. Load that page only when the
  // user opens an inspector; routine polling must not transfer model outputs.
  const selectedPage = query.data?.pages.findIndex((page) => page.items.some((call) => call.id === selectedId)) ?? -1;
  const detail = useQuery({
    queryKey: ["research-call-details", id, selectedId, selected?.status, selected?.outcome, selected?.attempts, live],
    enabled: !!selected && selectedPage >= 0,
    queryFn: async () => {
      const cursor = query.data?.pageParams[selectedPage];
      const page = await researchApi.calls(id, { cursor: typeof cursor === "string" ? cursor : null, include_raw: true, limit: 50 });
      const call = page.items.find((item) => item.id === selectedId);
      if (!call) throw new Error("Selected research call is no longer on this page");
      return call;
    },
    refetchInterval: selected && live ? 3000 : false,
  });
  const reps =
    repetitions ??
    (matrixCalls.length
      ? Math.max(...matrixCalls.map((c) => c.repetition_index)) + 1
      : 0);
  return (
    <div className="research-inspector">
      <h3>{t.ui.matrix}</h3>
      <p className="small muted">{t.ui.matrixHelp}</p>
      {matrixQuery.isError && (
        <ErrorState error={matrixQuery.error} retry={matrixQuery.refetch} />
      )}
      {matrixQuery.isPending ? (
        <Loading />
      ) : !matrixQuery.data ? null : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{t.ui.condition}</th>
                {Array.from({ length: reps }, (_, i) => (
                  <th key={i}>R{i} (index)</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {completionMatrix(matrixCalls, reps).map((row) => (
                <tr key={row.condition}>
                  <th>{conditionLabel(row.condition, t)}</th>
                  {row.cells.map((cell, i) => (
                    <td key={i}>
                      {cell.total ? `${formatNumber(cell.terminal)} / ${formatNumber(cell.total)}` : "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3>{t.ui.inspector}</h3>
      <p className="small muted">{t.ui.filterPrefix}{" "}{formatNumber(calls.length)}{" "}{t.ui.filterHelp}</p>
      <div className="research-controls">
        <label>
          {t.ui.condition}
          <select
            id="research-condition" name="research-condition"
            value={condition}
            onChange={(e) => setCondition(e.target.value)}
          >
            <option value="">{t.ui.allConditions}</option>
            {CONDITIONS.map((c) => (
              <option key={c} value={c}>{conditionLabel(c, t)}</option>
            ))}
          </select>
        </label>
        <label>
          {t.ui.outcome} / {t.ui.status}
          <select id="research-outcome" name="research-outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="">{t.ui.allOutcomes}</option>
            {[
              "pending",
              "started",
              "ok",
              "model_failure",
              "invalid_json",
              "schema_error",
              "infra_failure",
            ].map((o) => (
              <option key={o} value={o}>{({ pending: t.ui.callPending, started: t.ui.callStarted, ok: t.ui.callOk, model_failure: t.ui.callModelFailure, invalid_json: t.ui.callInvalidJson, schema_error: t.ui.callSchemaError, infra_failure: t.ui.callInfraFailure } as Record<string, string>)[o]}</option>
            ))}
          </select>
        </label>
        <Button
          variant="ghost"
          onClick={() => {
            query.refetch();
            matrixQuery.refetch();
          }}
        >{t.ui.refreshCalls}</Button>
      </div>
      {query.isError && (
        <ErrorState error={query.error} retry={query.refetch} />
      )}
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {[
                t.ui.order,
                t.ui.document,
                t.ui.condition,
                "R",
                t.ui.status,
                t.ui.outcome,
                t.ui.attempts,
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((call) => (
              <tr
                key={call.id}
                className="research-call-row"
                onClick={() => setSelectedId(call.id)}
              >
                <td>
                  <button
                    className="text-link"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedId(call.id);
                    }}
                    aria-label={t.ui.openCall.replace("{order}", String(call.order_position))}
                  >
                    {call.order_position}
                  </button>
                </td>
                <td>{call.sample_ref}</td>
                <td>{conditionLabel(call.condition, t)}</td>
                <td>{call.repetition_index}</td>
                <td><CallBadge value={call.status} /></td>
                <td><CallBadge value={call.outcome} /></td>
                <td>{formatNumber(call.attempts)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!query.isPending && !filtered.length && (
        <Empty title={t.ui.noCalls} />
      )}
      {query.hasNextPage && (
        <Button
          variant="outline"
          disabled={query.isFetching}
          onClick={() => query.fetchNextPage()}
        >{t.ui.nextCursor}</Button>
      )}
      <Dialog
        open={!!selectedId}
        onOpenChange={(v) => {
          if (!v) setSelectedId("");
        }}
      >
        <DialogContent
          title={t.ui.modelCall}
          description={t.ui.callHelp}
        >
          {selected ? (
            detail.isPending ? <Loading /> : detail.isError ? <ErrorState error={detail.error} retry={detail.refetch} /> : <CallDetails call={detail.data} />
          ) : (
            <p>{t.ui.missingCall}</p>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
export function CallDetails({ call }: { call: ResearchCall }) {
  const { t, locale } = useI18n();
  return (
    <div className="research-call-drawer">
      <div className="badge-row"><CallBadge value={call.status} /><CallBadge value={call.outcome} /></div>
      <Facts
        values={{
          ID: call.id,
          Condition: conditionLabel(call.condition, t),
          Sample: call.sample_ref,
          Repetition: call.repetition_index,
          Status: enumLabel({ pending: t.ui.callPending, started: t.ui.callStarted, terminal: t.ui.callTerminal }, call.status, t.ui.unknownStatus),
          "Parse / schema status":
            call.outcome === "ok"
              ? callLabel("ok", t)
              : call.outcome === "invalid_json" ||
                  call.outcome === "schema_error"
                ? callLabel(call.outcome, t)
                : t.ui.undefined,
          Outcome: callLabel(call.outcome, t),
          "Failure kind": call.failure_kind == null ? null : enumLabel(t.enums.failureKind, call.failure_kind, t.ui.unknownCategory),
          "Finish reason": call.finish_reason == null ? null : enumLabel(t.enums.finishReason, call.finish_reason, t.ui.unknownReason),
          Attempts: call.attempts,
          Error: call.error ? t.common.error : null,
          "Rendered prompt SHA-256": call.rendered_prompt_sha256,
          "Latency ms": call.latency_ms,
          "Input tokens": call.input_tokens,
          "Output tokens": call.output_tokens,
          "Cost USD": call.cost_usd,
        }}
      />
      <p className="dataset-note">{t.ui.ledgerHint}</p>
      {call.error && <details><summary>{locale === "kk" ? "Сервер диагностикасы (бастапқы мәтін)" : "Диагностика сервера (исходный текст)"}</summary><pre>{call.error}</pre></details>}
      <h3>{t.ui.rawOutput}</h3>
      <pre className="research-json">
        {call.raw_text ?? t.ui.noRaw}
      </pre>
    </div>
  );
}
