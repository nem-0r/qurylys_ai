import { apiFetch, USE_MOCKS } from "./client";
import type { CursorPage } from "./types";
import type {
  AnalysisExportFile,
  CallsOptions,
  Experiment,
  ExperimentCreate,
  FreezeInput,
  ResearchCall,
  ResearchAnalysis,
  ResearchRun,
  RunAction,
  RunCreate,
  RunProgress,
} from "./research-types";

/** Skip JSON string tokens, preserving 60-bit seeds without rounding them through Number. */
export function parseResearchJson(text: string): unknown {
  return JSON.parse(
    text.replace(
      /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g,
      (token) => {
        if (token.startsWith('"') || !/^-?\d+$/.test(token)) return token;
        return Number.isSafeInteger(Number(token))
          ? token
          : JSON.stringify(token);
      },
    ),
  );
}
async function researchRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await apiFetch(`/research${path}`, {
    ...(body === undefined
      ? {}
      : { method: "POST", body: JSON.stringify(body) }),
  });
  return parseResearchJson(await response.text()) as T;
}
const key = encodeURIComponent;
const mock = async () => (await import("./mocks/research")).researchMock;
export const researchApi = {
  experimentsPage: async (
    cursor?: string | null,
  ): Promise<CursorPage<Experiment>> =>
    USE_MOCKS
      ? (await mock()).experimentsPage(cursor)
      : researchRequest(
          `/experiments?limit=50${cursor ? `&cursor=${key(cursor)}` : ""}`,
        ),
  experiments: async (): Promise<Experiment[]> => {
    const items: Experiment[] = [];
    let cursor: string | null = null;
    do {
      const page: CursorPage<Experiment> =
        await researchApi.experimentsPage(cursor);
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return items;
  },
  experiment: async (id: string): Promise<Experiment> =>
    USE_MOCKS
      ? (await mock()).experiment(id)
      : researchRequest(`/experiments/${key(id)}`),
  createExperiment: async (input: ExperimentCreate): Promise<Experiment> =>
    USE_MOCKS
      ? (await mock()).createExperiment(input)
      : researchRequest("/experiments", input),
  freeze: async (id: string, input: FreezeInput): Promise<Experiment> =>
    USE_MOCKS
      ? (await mock()).freeze(id, input)
      : researchRequest(`/experiments/${key(id)}/freeze`, input),
  createRun: async (id: string, input: RunCreate): Promise<ResearchRun> =>
    USE_MOCKS
      ? (await mock()).createRun(id, input)
      : researchRequest(`/experiments/${key(id)}/runs`, input),
  runs: async (id: string): Promise<ResearchRun[]> =>
    USE_MOCKS
      ? (await mock()).runs(id)
      : researchRequest(`/experiments/${key(id)}/runs`),
  analysis: async (id: string): Promise<ResearchAnalysis> =>
    USE_MOCKS
      ? (await mock()).analysis(id)
      : researchRequest(`/runs/${key(id)}/analysis`),
  downloadExport: async (id: string, filename: AnalysisExportFile, analysisId?: string): Promise<Blob> => {
    if (USE_MOCKS) throw new Error("Synthetic analysis has no persisted export files");
    const response = await apiFetch(`/research/runs/${key(id)}/exports/${key(filename)}${analysisId ? `?analysis_id=${key(analysisId)}` : ""}`);
    return response.blob();
  },
  progress: async (id: string): Promise<RunProgress> =>
    USE_MOCKS
      ? (await mock()).progress(id)
      : researchRequest(`/runs/${key(id)}`),
  calls: async (
    id: string,
    options: CallsOptions = {},
  ): Promise<CursorPage<ResearchCall>> => {
    if (USE_MOCKS) return (await mock()).calls(id, options);
    const params = new URLSearchParams({
      limit: String(options.limit ?? 50),
      include_raw: String(options.include_raw ?? false),
    });
    if (options.cursor) params.set("cursor", options.cursor);
    if (options.status) params.set("status", options.status);
    return researchRequest(`/runs/${key(id)}/calls?${params}`);
  },
  allCalls: async (id: string): Promise<ResearchCall[]> => {
    const items: ResearchCall[] = [];
    let cursor: string | null = null;
    do {
      const page = await researchApi.calls(id, { cursor, limit: 200 });
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return items;
  },
  control: async (id: string, action: RunAction): Promise<ResearchRun> =>
    USE_MOCKS
      ? (await mock()).control(id, action)
      : researchRequest(`/runs/${key(id)}/${action}`, {}),
};
