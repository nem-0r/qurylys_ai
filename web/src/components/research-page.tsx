"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FlaskConical, LockKeyhole, Table2 } from "lucide-react";
import { api } from "@/lib/api/client";
import {
  EXPERIMENT_STATUSES,
  type Experiment,
  type ExperimentStatus,
} from "@/lib/api/types";
import type { BadgeTone } from "@/lib/status";
import { ru } from "@/lib/i18n";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
const tones: Record<ExperimentStatus, BadgeTone> = {
  planned: "neutral",
  pilot: "info",
  in_progress: "info",
  completed: "success",
  failed: "danger",
  incomplete: "warning",
};
function Results({ experiment }: { experiment: Experiment }) {
  const results = experiment.results;
  if (!results.length)
    return (
      <div className="research-empty">
        <span className="empty-chart">
          <Table2 size={30} strokeWidth={1} />
        </span>
        <h3>{ru.research.noResults}</h3>
        <p className="muted">{ru.research.resultsHint}</p>
      </div>
    );
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>{ru.analyzer.fields}</th>
            <th>{ru.common.language}</th>
            <th>{ru.research.matrix}</th>
            <th>{ru.research.accuracy}</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r, i) => (
            <tr key={i}>
              <td>{ru.fields[r.field]}</td>
              <td>{r.language}</td>
              <td>{r.condition}</td>
              <td className="tabular-nums">
                {r.accuracy.toLocaleString("ru-RU")} [
                {r.ci95.map((v) => v.toLocaleString("ru-RU")).join(" – ")}] · n=
                {r.sample_size.toLocaleString("ru-RU")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function ResearchPage() {
  const query = useQuery({
    queryKey: ["experiments"],
    queryFn: api.experiments,
  });
  const [selection, setSelection] = useState("");
  const experiment =
    query.data?.find((e) => e.id === selection) ?? query.data?.[0];
  return (
    <>
      <PageHeading
        title={ru.research.title}
        description={ru.research.subtitle}
      />
      {query.isPending ? (
        <Loading />
      ) : query.isError ? (
        <ErrorState retry={query.refetch} error={query.error} />
      ) : !experiment ? (
        <Empty title={ru.common.empty} />
      ) : (
        <>
          <div className="research-top">
            <section className="panel experiment-list">
              <div className="panel-toolbar">
                <h2>{ru.research.experiments}</h2>
                <FlaskConical size={17} />
              </div>
              {query.data.map((item) => (
                <button
                  key={item.id}
                  className={`experiment-option ${experiment.id === item.id ? "selected" : ""}`}
                  onClick={() => setSelection(item.id)}
                >
                  <strong>{item.name}</strong>
                  <Badge tone={tones[item.status]}>
                    {ru.research.statuses[item.status]}
                  </Badge>
                </button>
              ))}
            </section>
            <section className="panel experiment-config">
              <div className="panel-toolbar">
                <h2>{experiment.name}</h2>
                <Badge tone={experiment.frozen ? "success" : "neutral"}>
                  <LockKeyhole size={12} />
                  {experiment.frozen ? ru.research.frozen : ru.research.draft}
                </Badge>
              </div>
              <dl className="config-grid">
                <div>
                  <dt>{ru.research.path}</dt>
                  <dd>
                    {experiment.path === "A"
                      ? ru.research.pathA
                      : ru.research.pathB}
                  </dd>
                </div>
                <div>
                  <dt>{ru.research.model}</dt>
                  <dd>{experiment.model}</dd>
                </div>
                <div>
                  <dt>{ru.research.prompt}</dt>
                  <dd>
                    <code>{experiment.prompt_version}</code>
                  </dd>
                </div>
                <div>
                  <dt>{ru.research.params}</dt>
                  <dd>
                    <code>{JSON.stringify(experiment.params)}</code>
                  </dd>
                </div>
              </dl>
              <p className="dataset-note">{ru.research.dataset}</p>
            </section>
          </div>
          <section className="panel condition-panel">
            <div className="panel-toolbar">
              <div>
                <h2>{ru.research.matrix}</h2>
                <p className="small muted">{ru.research.matrixHint}</p>
              </div>
            </div>
            <div className="table-scroll">
              <table className="condition-matrix">
                <thead>
                  <tr>
                    <th>{ru.common.language}</th>
                    <th>{ru.research.standard}</th>
                    <th>{ru.research.variant}</th>
                  </tr>
                </thead>
                <tbody>
                  {(["RU", "KZ", "MIXED"] as const).map((language) => (
                    <tr key={language}>
                      <th>{language}</th>
                      {(["STANDARD", "VARIANT"] as const).map((condition) => {
                        const hasData = experiment.results.some(
                          (r) =>
                            r.language === language &&
                            r.condition === condition,
                        );
                        return (
                          <td key={condition}>
                            <span
                              className={`condition-dot ${hasData ? "has-data" : ""}`}
                            />
                            {hasData
                              ? ru.research.statuses.completed
                              : ru.research.noRuns}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="panel">
            <div className="panel-toolbar">
              <h2>{ru.research.results}</h2>
              <Button
                variant="outline"
                size="sm"
                disabled
                title={ru.research.noPredictions}
              >
                <Download size={14} />
                {ru.research.export}
              </Button>
            </div>
            <Results experiment={experiment} />
            <details className="prediction-inspector">
              <summary>{ru.research.inspect}</summary>
              <p className="muted">{ru.research.noPredictions}</p>
            </details>
          </section>
        </>
      )}
      <details className="status-reference">
        <summary>{ru.common.status}</summary>
        <div className="badge-row">
          {EXPERIMENT_STATUSES.map((status) => (
            <Badge key={status} tone={tones[status]}>
              {ru.research.statuses[status]}
            </Badge>
          ))}
        </div>
      </details>
    </>
  );
}
