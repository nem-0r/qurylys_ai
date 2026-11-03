import type {
  ChatMessage,
  DocumentPage,
  DocumentRecord,
  Experiment,
  ExtractedField,
  Finding,
  Job,
  Project,
  ProjectCreate,
  CursorPage,
  FieldsResponse,
  Review,
  ReviewInput,
  UploadResponse,
} from "./types";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";
export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");
export interface Problem {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  existing_id?: string;
  request_id?: string;
  errors?: { loc: string[]; msg: string }[];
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
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!response.ok) throw await parseProblem(response);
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
  jobs: async (id: string): Promise<Job[]> =>
    USE_MOCKS
      ? (await mocks()).jobs(id)
      : request(`/documents/${key(id)}/jobs`),
  job: async (id: string): Promise<Job> =>
    USE_MOCKS ? (await mocks()).job(id) : request(`/jobs/${key(id)}`),
  reprocess: async (id: string): Promise<Job> =>
    USE_MOCKS
      ? (await mocks()).reprocess(id)
      : request(`/documents/${key(id)}/reprocess`, {
          method: "POST",
          body: JSON.stringify({ methods: ["rule"] }),
          headers: { "Idempotency-Key": crypto.randomUUID() },
        }),
  file: (document: DocumentRecord) =>
    USE_MOCKS
      ? (document.file_url ?? "")
      : `${API_URL}/api/v1/documents/${key(document.id)}/file`,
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
  findings: async (id: string): Promise<Finding[]> =>
    USE_MOCKS
      ? (await mocks()).findings(id)
      : request(`/projects/${key(id)}/findings`),
  chat: async (id: string, message: string): Promise<ChatMessage> =>
    USE_MOCKS
      ? (await mocks()).chat(id, message)
      : request(`/projects/${key(id)}/chat`, {
          method: "POST",
          body: JSON.stringify({ message }),
        }),
  experiments: async (): Promise<Experiment[]> =>
    USE_MOCKS
      ? (await mocks()).experiments()
      : request("/research/experiments"),
  experiment: async (id: string): Promise<Experiment> =>
    USE_MOCKS
      ? (await mocks()).experiment(id)
      : request(`/research/experiments/${key(id)}`),
};
