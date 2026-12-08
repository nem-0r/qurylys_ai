import type { UploadOptions } from "./upload";
import type {
  BoqLinesResponse,
  DocumentPage,
  DocumentRecord,
  ExtractedField,
  Finding,
  FindingPatch,
  FindingsOptions,
  FindingsPage,
  ValidationRun,
  Job,
  Project,
  ProjectCreate,
  ProjectPatch,
  ProjectArchiveFilter,
  CursorPage,
  FieldsResponse,
  Review,
  ReviewInput,
  UploadResponse,
} from "./types";
import type { ChatAnswer, ChatRequest, ToolTraceEntry } from "./chat-types";
import type { ReviewSession, SessionDecisionInput } from "./review-types";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";
export const API_URL = "/api/v1";
export interface Problem {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  existing_id?: string;
  request_id?: string;
  details?: string[];
  /** incomplete-submission: units still unlabelled, e.g. `contract_date` or `unit/p2:r3`. */
  missing?: string[];
  errors?: ({ loc: string[]; msg: string } | {
    field_name: string; line_key?: string; code: string; message?: string;
  })[];
  tool_trace?: ToolTraceEntry[];
  model?: string;
}
export class ApiError extends Error {
  constructor(
    public status: number,
    public problem: Problem,
  ) {
    super([problem.title, problem.detail].filter(Boolean).join(": "));
    this.name = "ApiError";
  }
}
export async function parseProblem(response: Response): Promise<ApiError> {
  let body: Partial<Problem> = {};
  try {
    const parsed: unknown = await response.json();
    if (parsed && typeof parsed === "object") body = parsed as Partial<Problem>;
  } catch {
    /* HTTP errors can have an empty body. */
  }
  return new ApiError(response.status, {
    ...body,
    status: response.status,
    title:
      typeof body?.title === "string" ? body.title : `API ${response.status}`,
  });
}
/** Every browser transport uses the same-origin BFF; credentials stay on the server. */
export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.delete("Authorization");
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers,
    // Surface redirects explicitly instead of leaving the same-origin API.
    redirect: "error",
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) throw await parseProblem(response);
  return response;
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init);
  return response.json() as Promise<T>;
}
async function collection<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const page: CursorPage<T> = await request(
      `${path}${path.includes("?") ? "&" : "?"}limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`,
    );
    items.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}
const key = encodeURIComponent;
const mocks = async () => (await import("./mocks")).mockApi;
export const api = {
  projects: async (): Promise<Project[]> =>
    USE_MOCKS ? (await (await mocks()).projects()).filter((p) => !p.archived_at) : collection("/projects"),
  listProjects: async (archived: ProjectArchiveFilter): Promise<Project[]> =>
    USE_MOCKS
      ? (await (await mocks()).projects()).filter((p) => archived === "all" || (archived === "archived") === !!p.archived_at)
      : collection(`/projects?archived=${archived}`),
  updateProject: async (id: string, input: ProjectPatch): Promise<Project> =>
    USE_MOCKS ? (await mocks()).updateProject(id, input) : request(`/projects/${key(id)}`, { method: "PATCH", body: JSON.stringify(input) }),
  archiveProject: async (id: string, archived: boolean): Promise<Project> =>
    USE_MOCKS ? (await mocks()).archiveProject(id, archived) : request(`/projects/${key(id)}/${archived ? "archive" : "restore"}`, { method: "POST" }),
  createProject: async (input: ProjectCreate): Promise<Project> =>
    USE_MOCKS
      ? (await mocks()).createProject(input)
      : request("/projects", { method: "POST", body: JSON.stringify(input) }),
  project: async (id: string): Promise<Project> =>
    USE_MOCKS ? (await mocks()).project(id) : request(`/projects/${key(id)}`),
  documents: async (projectId: string): Promise<DocumentRecord[]> =>
    USE_MOCKS
      ? (await mocks()).documents(projectId)
      : collection(`/projects/${key(projectId)}/documents`),
  upload: async (
    projectId: string,
    file: File,
    kind: DocumentRecord["doc_type"],
    idempotencyKey = crypto.randomUUID(),
    options?: UploadOptions,
  ): Promise<UploadResponse> => {
    if (USE_MOCKS) return (await mocks()).upload(projectId, file, kind);
    if (options) return (await import("./upload")).uploadPdf(projectId, file, kind, idempotencyKey, options);
    const body = new FormData();
    body.append("file", file);
    body.append("doc_type", kind);
    return request(`/projects/${key(projectId)}/documents`, {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
    });
  },
  document: async (id: string): Promise<DocumentRecord> =>
    USE_MOCKS ? (await mocks()).document(id) : request(`/documents/${key(id)}`),
  pages: async (id: string): Promise<DocumentPage[]> =>
    USE_MOCKS
      ? (await mocks()).pages(id)
      : request(`/documents/${key(id)}/pages`),
  fields: async (id: string): Promise<ExtractedField[]> =>
    USE_MOCKS
      ? (await mocks()).fields(id)
      : (await request<FieldsResponse>(`/documents/${key(id)}/fields`)).fields,
  boqLines: async (id: string): Promise<BoqLinesResponse> =>
    USE_MOCKS
      ? (await mocks()).boqLines(id)
      : request(`/documents/${key(id)}/boq-lines`),
  jobs: async (id: string): Promise<Job[]> =>
    USE_MOCKS
      ? (await mocks()).jobs(id)
      : request(`/documents/${key(id)}/jobs`),
  job: async (id: string): Promise<Job> =>
    USE_MOCKS ? (await mocks()).job(id) : request(`/jobs/${key(id)}`),
  cancelJob: async (id: string): Promise<Job> =>
    USE_MOCKS
      ? (await mocks()).cancelJob(id)
      : request(`/jobs/${key(id)}/cancel`, { method: "POST" }),
  reprocess: async (id: string, methods: ("rule" | "llm")[] = ["rule"]): Promise<Job> =>
    USE_MOCKS
      ? (await mocks()).reprocess(id)
      : request(`/documents/${key(id)}/reprocess`, {
          method: "POST",
          body: JSON.stringify({ methods }),
          headers: { "Idempotency-Key": crypto.randomUUID() },
        }),
  original: async (document: Pick<DocumentRecord, "id" | "file_url">, signal?: AbortSignal): Promise<Blob> => {
    // Mock originals are local fixture/object URLs; never attach API credentials.
    const response = USE_MOCKS
      ? await fetch(document.file_url ?? "", { signal, redirect: "error" })
      : await apiFetch(`/documents/${key(document.id)}/file`, { signal });
    if (!response.ok) throw await parseProblem(response);
    return response.blob();
  },
  review: async (
    documentId: string,
    fieldId: string,
    input: ReviewInput,
  ): Promise<Review> => {
    if (
      input.action === "correct" &&
      (!input.value?.trim() || !input.reason_code)
    ) {
      throw new Error("Correction requires a value and a reason");
    }
    return USE_MOCKS
      ? (await mocks()).review(documentId, fieldId, input)
      : request(
          `/documents/${key(documentId)}/fields/${key(fieldId)}/reviews`,
          { method: "POST", body: JSON.stringify(input) },
        );
  },
  fieldReviewsPage: async (
    documentId: string,
    fieldId: string,
    cursor: string | null = null,
    signal?: AbortSignal,
  ): Promise<CursorPage<Review>> => {
    if (USE_MOCKS) return (await mocks()).fieldReviewsPage(documentId, fieldId, cursor);
    const params = new URLSearchParams({ limit: "50" });
    if (cursor) params.set("cursor", cursor);
    return request(`/documents/${key(documentId)}/fields/${key(fieldId)}/reviews?${params}`, { signal });
  },
  validate: async (id: string): Promise<ValidationRun> =>
    USE_MOCKS
      ? (await mocks()).validate(id)
      : request(`/projects/${key(id)}/validate`, { method: "POST" }),
  findingsPage: async (id: string, options: FindingsOptions = {}, signal?: AbortSignal): Promise<FindingsPage> => {
    signal?.throwIfAborted();
    if (USE_MOCKS) {
      const page = await (await mocks()).findingsPage(id, options);
      signal?.throwIfAborted();
      return page;
    }
    const params = new URLSearchParams({ limit: "50" });
    if (options.cursor) params.set("cursor", options.cursor);
    if (options.run_id) params.set("run_id", options.run_id);
    for (const name of ["category", "severity", "status"] as const) {
      if (options[name]) params.set(name, options[name]);
    }
    return request(`/projects/${key(id)}/findings?${params}`, { signal });
  },
  findings: async (id: string, signal?: AbortSignal): Promise<FindingsPage> => {
    const first = await api.findingsPage(id, {}, signal);
    signal?.throwIfAborted();
    const items = [...first.items];
    let cursor = first.next_cursor;
    // Pin every page to the first run: a concurrent validation must not mix snapshots.
    const seen = new Set<string>();
    while (cursor) {
      if (!first.run || seen.has(cursor)) throw new Error("Invalid findings pagination");
      seen.add(cursor);
      const page = await api.findingsPage(id, { cursor, run_id: first.run.id }, signal);
      signal?.throwIfAborted();
      if (page.run?.id !== first.run.id) throw new Error("Validation run changed during pagination");
      items.push(...page.items);
      cursor = page.next_cursor;
    }
    return { ...first, items, next_cursor: null };
  },
  finding: async (id: string, signal?: AbortSignal): Promise<Finding> => {
    signal?.throwIfAborted();
    const finding: Finding = USE_MOCKS
      ? await (await mocks()).finding(id)
      : await request(`/findings/${key(id)}`, { signal });
    signal?.throwIfAborted();
    return finding;
  },
  updateFinding: async (id: string, input: FindingPatch): Promise<Finding> =>
    USE_MOCKS
      ? (await mocks()).updateFinding(id, input)
      : request(`/findings/${key(id)}`, { method: "PATCH", body: JSON.stringify(input) }),
  /** `idempotencyKey` is one per user click; reuse it when retrying the same click. */
  startReview: async (projectId: string, idempotencyKey?: string): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.start(projectId)
      : request(`/projects/${key(projectId)}/reviews`, { method: "POST", ...(idempotencyKey ? { headers: { "Idempotency-Key": idempotencyKey } } : {}) }),
  reviewSession: async (id: string): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.get(id)
      : request(`/reviews/${key(id)}`),
  resumeReview: async (id: string, input: SessionDecisionInput): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.resume(id, input)
      : request(`/reviews/${key(id)}/resume`, { method: "POST", body: JSON.stringify(input) }),
  recoverReview: async (id: string): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.get(id)
      : request(`/reviews/${key(id)}/recover`, { method: "POST" }),
  chat: async (id: string, input: ChatRequest, signal?: AbortSignal): Promise<ChatAnswer> => {
    signal?.throwIfAborted();
    if (USE_MOCKS) {
      const answer = await (await mocks()).chat(id, input);
      signal?.throwIfAborted();
      return answer;
    }
    return request(`/projects/${key(id)}/chat`, {
      method: "POST", body: JSON.stringify(input), signal,
    });
  },
  experiments: async () =>
    (await import("./research")).researchApi.experiments(),
  experiment: async (id: string) =>
    (await import("./research")).researchApi.experiment(id),
};
