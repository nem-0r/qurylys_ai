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
  CursorPage,
  FieldsResponse,
  Review,
  ReviewInput,
  UploadResponse,
} from "./types";
import type { ChatAnswer, ChatRequest, ToolTraceEntry } from "./chat-types";
import type { ReviewSession, SessionDecisionInput } from "./review-types";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";
export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"
).replace(/\/$/, "");
export interface Problem {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  existing_id?: string;
  request_id?: string;
  details?: string[];
  errors?: { loc: string[]; msg: string }[];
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
/** Every live API transport (including binary originals) shares authentication. */
export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = process.env.NEXT_PUBLIC_API_TOKEN;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    ...init,
    headers,
    // Never forward the token through an unexpected redirect.
    redirect: "error",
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
      `${path}?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`,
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
    USE_MOCKS ? (await mocks()).projects() : collection("/projects"),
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
  ): Promise<UploadResponse> => {
    if (USE_MOCKS) return (await mocks()).upload(projectId, file, kind);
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
  reprocess: async (id: string): Promise<Job> =>
    USE_MOCKS
      ? (await mocks()).reprocess(id)
      : request(`/documents/${key(id)}/reprocess`, {
          method: "POST",
          body: JSON.stringify({ methods: ["rule"] }),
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
  findingsPage: async (id: string, options: FindingsOptions = {}): Promise<FindingsPage> => {
    if (USE_MOCKS) return (await mocks()).findingsPage(id, options);
    const params = new URLSearchParams({ limit: "50" });
    if (options.cursor) params.set("cursor", options.cursor);
    if (options.run_id) params.set("run_id", options.run_id);
    return request(`/projects/${key(id)}/findings?${params}`);
  },
  findings: async (id: string): Promise<FindingsPage> => {
    const first = await api.findingsPage(id);
    const items = [...first.items];
    let cursor = first.next_cursor;
    // Pin every page to the first run: a concurrent validation must not mix snapshots.
    const seen = new Set<string>();
    while (cursor) {
      if (!first.run || seen.has(cursor)) throw new Error("Invalid findings pagination");
      seen.add(cursor);
      const page = await api.findingsPage(id, { cursor, run_id: first.run.id });
      if (page.run?.id !== first.run.id) throw new Error("Validation run changed during pagination");
      items.push(...page.items);
      cursor = page.next_cursor;
    }
    return { ...first, items, next_cursor: null };
  },
  finding: async (id: string): Promise<Finding> =>
    USE_MOCKS ? (await mocks()).finding(id) : request(`/findings/${key(id)}`),
  updateFinding: async (id: string, input: FindingPatch): Promise<Finding> =>
    USE_MOCKS
      ? (await mocks()).updateFinding(id, input)
      : request(`/findings/${key(id)}`, { method: "PATCH", body: JSON.stringify(input) }),
  startReview: async (projectId: string): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.start(projectId)
      : request(`/projects/${key(projectId)}/reviews`, { method: "POST" }),
  reviewSession: async (id: string): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.get(id)
      : request(`/reviews/${key(id)}`),
  resumeReview: async (id: string, input: SessionDecisionInput): Promise<ReviewSession> =>
    USE_MOCKS
      ? (await import("./mocks/reviews")).reviewMock.resume(id, input)
      : request(`/reviews/${key(id)}/resume`, { method: "POST", body: JSON.stringify(input) }),
  chat: async (id: string, input: ChatRequest): Promise<ChatAnswer> =>
    USE_MOCKS
      ? (await mocks()).chat(id, input)
      : request(`/projects/${key(id)}/chat`, {
          method: "POST",
          body: JSON.stringify(input),
        }),
  experiments: async () =>
    (await import("./research")).researchApi.experiments(),
  experiment: async (id: string) =>
    (await import("./research")).researchApi.experiment(id),
};
