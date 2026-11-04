"use client";
import { useEffect, useState } from "react";
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { LockKeyhole } from "lucide-react";
import { USE_MOCKS } from "@/lib/api/client";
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
  errorText,
  EXPERIMENT_BADGES,
  isLive,
  outcomeCounts,
  RUN_BADGES,
} from "@/lib/research";
import { ResearchAnalysisPanel } from "./research-analysis";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Dialog, DialogContent } from "./ui/dialog";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
function Json({ value }: { value: unknown }) {
  return <pre className="research-json">{JSON.stringify(value, null, 2)}</pre>;
}
function Problem({ error }: { error: unknown }) {
  return error ? (
    <p className="error" role="alert">
      {errorText(error)}
    </p>
  ) : null;
}
function Facts({ values }: { values: Record<string, unknown> }) {
  return (
    <dl className="config-grid">
      {Object.entries(values).map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>
            <code>{value == null ? "—" : String(value)}</code>
          </dd>
        </div>
      ))}
    </dl>
  );
}
export function ResearchPage() {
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
        title="Research Lab"
        description="Path A · Эксперименты, воспроизводимые прогоны и журнал вызовов"
        action={
          <Button onClick={() => setCreate(true)}>Создать эксперимент</Button>
        }
      />
      {USE_MOCKS && (
        <p className="dataset-note">
          Mock-режим · синтетические вызовы, без результатов анализа.
        </p>
      )}
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState error={query.error} retry={query.refetch} />
      ) : (
        <>
          <section className="panel experiment-list">
            <div className="panel-toolbar">
              <h2>Эксперименты</h2>
              <Button variant="ghost" onClick={() => query.refetch()}>
                Обновить
              </Button>
            </div>
            {!query.data.length && <Empty title="Экспериментов пока нет" />}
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
                  {EXPERIMENT_BADGES[item.status]?.label ?? item.status}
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
        title="Новый эксперимент"
        description="Укажите точный model_id, шаблоны contract/boq и выходные схемы. Seeds вычисляет сервер."
      >
        <form
          className="form-stack"
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
        >
          <label>
            Конфигурация (JSON)
            <textarea
              rows={18}
              required
              value={input}
              onChange={(e) => setInput(e.target.value)}
              spellCheck={false}
            />
          </label>
          <Problem error={mutation.error} />
          <Button disabled={mutation.isPending}>Создать черновик</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
function ExperimentDetail({ id }: { id: string }) {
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
            {EXPERIMENT_BADGES[e.status]?.label ?? e.status}
          </Badge>
        </div>
        <Facts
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
            "Frozen at": e.frozen_at,
            "Derived from": e.derived_from_id,
            "Budget cap USD": e.budget_cap_usd,
          }}
        />
        {e.frozen_at ? (
          <p className="dataset-note">
            <LockKeyhole size={14} /> Конфигурация зафиксирована и доступна
            только для чтения. Для изменений создайте новый эксперимент с
            derived_from_id.
          </p>
        ) : (
          <p className="dataset-note">
            Черновик. API не возвращает params и шаблоны до freeze; после
            фиксации они доступны в манифесте.
          </p>
        )}
        <details className="prediction-inspector" open={!!e.freeze_manifest}>
          <summary>Манифест: hashes, model config, params, seeds</summary>
          {e.freeze_manifest ? (
            <Json value={e.freeze_manifest} />
          ) : (
            <p>Манифест появится после фиксации.</p>
          )}
        </details>
        {e.status === "draft" && (
          <Button variant="outline" onClick={() => setFreeze(true)}>
            Зафиксировать конфигурацию
          </Button>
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
        title="Зафиксировать конфигурацию?"
        description="После freeze редактирование запрещено. Для final нужен frozen dataset и завершённый pilot в цепочке конфигураций."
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
            Normalization SHA-256
            <input name="normalization" required pattern="[a-fA-F0-9]{64}" />
          </label>
          <label>
            Scoring SHA-256
            <input name="scoring" required pattern="[a-fA-F0-9]{64}" />
          </label>
          <label>
            Final / synthetic dataset UUID (необязательно)
            <input name="dataset" />
          </label>
          <label>
            Автор фиксации
            <input name="author" defaultValue="researcher" />
          </label>
          <Problem error={mutation.error} />
          <Button disabled={mutation.isPending}>Подтвердить freeze</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
export function RunsPanel({ experiment }: { experiment: Experiment }) {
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
      ? "Сначала загрузите актуальный список прогонов."
      : experiment.status !== "frozen"
      ? "Нужна зафиксированная конфигурация."
      : !experiment.freeze_manifest?.dataset
        ? "Конфигурация должна быть зафиксирована с frozen dataset."
        : finalExists
          ? "Final run уже существует."
          : !pilotDone
            ? "Нужен завершённый pilot в цепочке конфигураций. Для pilot в родительской конфигурации проверьте требования через API."
            : "");
  const runId = opened || serverRuns.at(-1)?.id || "";
  return (
    <section className="panel">
      <div className="panel-toolbar">
        <h2>Прогоны</h2>
        <Button variant="ghost" disabled={runs.isFetching} onClick={() => runs.refetch()}>Обновить прогоны</Button>
      </div>
      <p className="dataset-note">
        Прогоны текущей конфигурации загружаются с сервера, включая созданные через CLI.
        Создание плана не запускает вызовы модели. Для запуска требуется отдельное подтверждение.
      </p>
      <div className="research-controls">
        <label>
          Dataset UUID (если требуется)
          <input
            value={dataset}
            onChange={(e) => {
              setDataset(e.target.value);
              setFinalRefusal("");
            }}
            placeholder="Автовыбор сервером"
          />
        </label>
        <Button
          onClick={() => {
            mutation.reset();
            setConfirmation("pilot");
          }}
        >
          Создать pilot
        </Button>
        <span
          tabIndex={0}
          title={finalReason || "Сервер проверит все требования final"}
        >
          <Button
            disabled={!!finalReason}
            onClick={() => {
              mutation.reset();
              setConfirmation("final");
            }}
          >
            Создать final
          </Button>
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
        >
          Проверить требования final через API
        </Button>
      )}
      {runs.isPending && <Loading />}
      {runs.isError && <ErrorState error={runs.error} retry={runs.refetch} />}
      {!runs.isPending && !runs.isError && !serverRuns.length && <p>У этой конфигурации пока нет прогонов.</p>}
      {serverRuns.map((run) => {
        const state = run.status;
        return (
          <button
            className={`experiment-option ${runId === run.id ? "selected" : ""}`}
            key={run.id}
            onClick={() => setOpened(run.id)}
          >
            <code>{run.id}</code>
            <Badge tone="info">{run.kind}</Badge>
            <Badge tone={RUN_BADGES[state]?.tone}>
              {RUN_BADGES[state]?.label ?? state}
            </Badge>
            {runs.isError && <span className="error">Список не обновлён</span>}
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
        <label>
          Открыть прогон по ID
          <input name="runId" required />
        </label>
        <Button variant="outline">Открыть</Button>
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
        <Empty title="Откройте или создайте прогон" />
      )}
      <Dialog
        open={!!confirmation}
        onOpenChange={(v) => {
          if (!v) setConfirmation(null);
        }}
      >
        <DialogContent
          title={`Создать ${confirmation} run?`}
          description="Сервер проверит требования. При успехе будет создан план вызовов; запуск выполняется отдельной командой Start."
        >
          <p>Dataset: {dataset || "автовыбор сервером"}</p>
          <Problem error={mutation.error} />
          <div className="research-controls">
            <Button variant="outline" onClick={() => setConfirmation(null)}>
              Назад
            </Button>
            <Button
              disabled={mutation.isPending}
              onClick={() =>
                confirmation &&
                mutation.mutate(confirmation, {
                  onError: (error) => {
                    if (confirmation === "final")
                      setFinalRefusal(errorText(error));
                  },
                })
              }
            >
              Подтвердить создание
            </Button>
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
  if (!query.data.config_id) return <p role="alert" className="error">API не вернул ID конфигурации прогона. Обновите backend на порту 8001, затем повторите загрузку.</p>;
  if (query.data.config_id !== configId) return <p role="alert" className="error">Прогон относится к другой конфигурации: <code>{query.data.config_id}</code>. Выберите соответствующий эксперимент. Действия и результаты этого прогона здесь недоступны.</p>;
  const p = query.data,
    counts = outcomeCounts(p),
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
    start: `Запустить ${p.kind}`,
    pause: "Приостановить",
    resume: "Продолжить",
    cancel: "Отменить прогон",
  };
  return (
    <div className="research-run-detail">
      <div className="panel-toolbar">
        <h3>
          <code>{id}</code>
        </h3>
        <Badge tone="info">{p.kind}</Badge>
        <Badge tone={badge?.tone}>{badge?.label ?? p.status}</Badge>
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
        <Button variant="ghost" onClick={() => query.refetch()}>
          Обновить
        </Button>
      </div>
      {p.failure_reason && <p className="error">{p.failure_reason}</p>}
      <div className="research-counts" aria-live="polite">
        {Object.entries(counts).map(([name, count]) => (
          <div key={name}>
            <span>{name}</span>
            <strong>{count}</strong>
          </div>
        ))}
      </div>
      <p>
        Terminal: {p.by_status.terminal} / {p.planned_calls} · Cost USD
        (ledger): <code>{p.cost_usd}</code>
      </p>
      <progress
        className="research-progress"
        aria-label="Завершённые вызовы"
        max={p.planned_calls || 1}
        value={p.by_status.terminal}
      />
      <p className="small muted">
        model_failure = invalid_json + schema_error. Terminal включает все
        исходы; это завершённость исполнения, не точность.
      </p>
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
          title={confirmation ? `${labels[confirmation]}?` : "Подтверждение"}
          description={
            confirmation === "cancel"
              ? "План и выполненные вызовы сохранятся. Pending-вызовы выполняться не будут."
              : confirmation === "start"
                ? "Вызовы будут отправлены провайдеру из конфигурации; возможны расходы согласно бюджету."
                : confirmation === "resume"
                  ? "Resume предполагает отсутствие активного worker; started-вызовы возвращаются в pending."
                  : "Пауза остановит выдачу новых вызовов. Уже начатый вызов может завершиться."
          }
        >
          <code>{id}</code>
          <Problem error={mutation.error} />
          <div className="research-controls">
            <Button variant="outline" onClick={() => setConfirmation(null)}>
              Назад
            </Button>
            <Button
              disabled={mutation.isPending}
              onClick={() => confirmation && mutation.mutate(confirmation)}
            >
              Подтвердить
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
function CallsInspector({
  id,
  repetitions,
  live,
}: {
  id: string;
  repetitions: number | null;
  live: boolean;
}) {
  const [condition, setCondition] = useState("");
  const [outcome, setOutcome] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const query = useInfiniteQuery({
    queryKey: ["research-calls", id],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      researchApi.calls(id, {
        cursor: pageParam,
        include_raw: true,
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
  const reps =
    repetitions ??
    (matrixCalls.length
      ? Math.max(...matrixCalls.map((c) => c.repetition_index)) + 1
      : 0);
  return (
    <div className="research-inspector">
      <h3>Матрица: 6 условий × повторения</h3>
      <p className="small muted">
        Terminal / всего по всем страницам плана. Матрица включает ошибки модели
        и инфраструктуры.
      </p>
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
                <th>Условие</th>
                {Array.from({ length: reps }, (_, i) => (
                  <th key={i}>R{i} (index)</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {completionMatrix(matrixCalls, reps).map((row) => (
                <tr key={row.condition}>
                  <th>{row.condition}</th>
                  {row.cells.map((cell, i) => (
                    <td key={i}>
                      {cell.total ? `${cell.terminal} / ${cell.total}` : "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3>Инспектор вызовов</h3>
      <p className="small muted">
        Фильтры применяются к загруженным страницам: {calls.length} вызовов. API
        также поддерживает серверные фильтры; эта таблица фильтрует уже загруженные страницы. Матрица выше всегда охватывает весь план.
      </p>
      <div className="research-controls">
        <label>
          Condition
          <select
            value={condition}
            onChange={(e) => setCondition(e.target.value)}
          >
            <option value="">Все условия</option>
            {CONDITIONS.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          Outcome / status
          <select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="">Все исходы</option>
            {[
              "pending",
              "started",
              "ok",
              "model_failure",
              "invalid_json",
              "schema_error",
              "infra_failure",
            ].map((o) => (
              <option key={o}>{o}</option>
            ))}
          </select>
        </label>
        <Button
          variant="ghost"
          onClick={() => {
            query.refetch();
            matrixQuery.refetch();
          }}
        >
          Обновить вызовы
        </Button>
      </div>
      {query.isError && (
        <ErrorState error={query.error} retry={query.refetch} />
      )}
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              {[
                "Порядок",
                "Документ",
                "Условие",
                "R",
                "Статус",
                "Исход",
                "Попытки",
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
                    aria-label={`Открыть вызов ${call.order_position}`}
                  >
                    {call.order_position}
                  </button>
                </td>
                <td>{call.sample_ref}</td>
                <td>{call.condition}</td>
                <td>{call.repetition_index}</td>
                <td>{call.status}</td>
                <td>{call.outcome ?? "—"}</td>
                <td>{call.attempts}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!query.isPending && !filtered.length && (
        <Empty title="В загруженных страницах нет подходящих вызовов" />
      )}
      {query.hasNextPage && (
        <Button
          variant="outline"
          disabled={query.isFetching}
          onClick={() => query.fetchNextPage()}
        >
          Следующая страница (cursor)
        </Button>
      )}
      <Dialog
        open={!!selectedId}
        onOpenChange={(v) => {
          if (!v) setSelectedId("");
        }}
      >
        <DialogContent
          title="Вызов модели"
          description="Данные вызова из research API."
        >
          {selected ? (
            <CallDetails call={selected} />
          ) : (
            <p>Вызов отсутствует в загруженных страницах.</p>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
export function CallDetails({ call }: { call: ResearchCall }) {
  return (
    <div className="research-call-drawer">
      <Facts
        values={{
          ID: call.id,
          Condition: call.condition,
          Sample: call.sample_ref,
          Repetition: call.repetition_index,
          Status: call.status,
          "Parse / schema status":
            call.outcome === "ok"
              ? "ok"
              : call.outcome === "invalid_json" ||
                  call.outcome === "schema_error"
                ? call.outcome
                : "Не определён",
          Outcome: call.outcome,
          "Failure kind": call.failure_kind,
          "Finish reason": call.finish_reason,
          Attempts: call.attempts,
          Error: call.error,
          "Rendered prompt SHA-256": call.rendered_prompt_sha256,
          "Latency ms": call.latency_ms,
          "Input tokens": call.input_tokens,
          "Output tokens": call.output_tokens,
          "Cost USD": call.cost_usd,
        }}
      />
      <p className="dataset-note">
        Токены и стоимость суммируются по всем попыткам в ledger; latency относится к последней записанной попытке. «—» означает отсутствие данных. В mock-режиме эти измерения не создаются.
      </p>
      <h3>Raw output</h3>
      <pre className="research-json">
        {call.raw_text ?? "Raw output отсутствует"}
      </pre>
    </div>
  );
}
